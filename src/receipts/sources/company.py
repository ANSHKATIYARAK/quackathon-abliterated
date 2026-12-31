"""GLEIF and Finnhub company data source."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from receipts.contracts import Call, CallResult, Claim, Evidence
from receipts.sources.countries import country_code
from receipts.sources.numbers import same_number
from receipts.sources.text import fold

GLEIF_SOURCE = "GLEIF"
GLEIF_URL = "https://search.gleif.org"
FINNHUB_SOURCE = "Finnhub"
FINNHUB_URL = "https://finnhub.io"

_LEGAL_SUFFIXES = {
    "limited",
    "ltd",
    "inc",
    "incorporated",
    "corp",
    "corporation",
    "llc",
    "plc",
    "co",
    "company",
    "sa",
    "ag",
    "gmbh",
    "nv",
    "bv",
    "se",
    "lp",
    "llp",
    "pte",
    "pvt",
    "private",
}

# How each exchange is written, and its country.
_EXCHANGES: dict[str, tuple[str, tuple[str, ...]]] = {
    "nasdaq": ("US", ("nasdaq",)),
    "nyse": ("US", ("nyse", "new york stock exchange")),
    "lse": ("GB", ("lse", "london stock exchange")),
    "nse": ("IN", ("nse", "national stock exchange of india", "national stock exchange")),
    "bse": ("IN", ("bse", "bombay stock exchange")),
    "tokyo": ("JP", ("tokyo stock exchange", "tokyo")),
    "toronto": ("CA", ("tsx", "toronto stock exchange", "toronto")),
}
_CURRENCY_SIGNS = {"₹": "INR", "€": "EUR", "£": "GBP", "$": "USD"}
_CURRENCY_WORDS = {
    "rupee": "INR",
    "rupees": "INR",
    "dollar": "USD",
    "dollars": "USD",
    "euro": "EUR",
    "euros": "EUR",
    "pound": "GBP",
    "pounds": "GBP",
    "yen": "JPY",
}
_CODE_RE = re.compile(r"\b(USD|EUR|GBP|INR|JPY|CNY|CAD|AUD|CHF|HKD|SGD|KRW|TWD|SEK|DKK|NOK|BRL)\b")
# Prices move all day, so only a big difference proves a live value wrong.
_MOVES = 0.25
_NEGATION_RE = re.compile(
    r"\b(?:not|never|didn'?t|did\s+not|doesn'?t|does\s+not|isn'?t|is\s+not|wasn'?t|was\s+not|no\s+longer)\b",
    re.IGNORECASE,
)


def _strip_suffixes(text: str) -> str:
    compact = re.sub(r"\b([a-z])\.([a-z])\.?(?=\s|$)", r"\1\2", text, flags=re.IGNORECASE)
    tokens = fold(compact).split()
    while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _is_negated(claim: Claim) -> bool:
    if claim.facts.get("negated"):
        return False  # the engine already turns the answer around for these
    name = (claim.facts.get("name") or "").strip()
    text = re.sub(re.escape(name), "", claim.text, flags=re.IGNORECASE) if name else claim.text
    return bool(_NEGATION_RE.search(text))


def _same_company(claimed: str, actual: str) -> bool:
    """ "Apple" and "Apple Inc." are the same. "Google" and "Alphabet Inc" can't be confirmed."""
    ours, theirs = _strip_suffixes(claimed).split(), _strip_suffixes(actual).split()
    size = min(len(ours), len(theirs))
    return size > 0 and ours[:size] == theirs[:size]


def _currency(value: str) -> str | None:
    """The currency a value is written in, if it says. "other" when we can't tell which one."""
    code = _CODE_RE.search(value)
    if code:
        return code[1]
    if re.search(r"\b(?!US)[A-Z]{1,2}\$|¥", value):
        return "other"
    word = next((w for w in fold(value).split() if w in _CURRENCY_WORDS), None)
    sign = next((code for sign, code in _CURRENCY_SIGNS.items() if sign in value), None)
    return sign or (_CURRENCY_WORDS[word] if word else None)


def _compare_money(claim: Claim, value: str, actual: float, currency: object) -> bool | None:
    """True or False when sure. Raises ValueError if the value isn't a number."""
    stated = _currency(value)
    number = _CODE_RE.sub("", value)
    number = re.sub(
        "|".join(rf"\b{word}\b" for word in _CURRENCY_WORDS), "", number, flags=re.IGNORECASE
    )
    matches = same_number(number, actual, live=True)
    known = currency if isinstance(currency, str) and currency else None
    if stated and stated != (known or "USD"):
        return None
    if not stated and known not in (None, "USD"):
        return None
    if re.search(r"\b(19|20)\d\d\b", claim.text):
        return None  # Finnhub only knows today's value, and the claim is about some other day
    if matches:
        return True
    if same_number(number, actual, slack=actual * _MOVES):
        return None  # close enough that it was probably right recently
    return False


def _parse_day(text: str) -> tuple[int, ...] | None:
    """ "1980", "1980-12", "December 1980" or "12 December 1980" -> (1980, 12, 12), as far as given."""
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text.strip().replace(",", " "))
    text = " ".join(text.split())
    for pattern, size in _DAY_FORMATS:
        try:
            day = datetime.strptime(text, pattern)
        except ValueError:
            continue
        return (day.year, day.month, day.day)[:size]
    return None


_DAY_FORMATS = [
    ("%Y-%m-%d", 3),
    ("%B %d %Y", 3),
    ("%b %d %Y", 3),
    ("%d %B %Y", 3),
    ("%d %b %Y", 3),
    ("%Y-%m", 2),
    ("%B %Y", 2),
    ("%b %Y", 2),
    ("%Y", 1),
]


def _normalize_status(text: str) -> str:
    key = fold(text)
    if key in {"active", "operating", "open"}:
        return "ACTIVE"
    if key in {"inactive", "dissolved", "defunct", "closed", "liquidated"}:
        return "INACTIVE"
    return key.upper()


def _find_exchange(text: str) -> str | None:
    padded = f" {fold(text)} "
    for key, (_, names) in _EXCHANGES.items():
        if any(f" {name} " in padded for name in names):
            return key
    return None


def _compare_exchanges(claimed: str, actual: str) -> bool | None:
    """True or False when sure. A company can be listed in two countries, and Finnhub shows one."""
    if fold(claimed) == fold(actual):
        return True
    ours, theirs = _find_exchange(claimed), _find_exchange(actual)
    if not ours or not theirs:
        return None
    if ours == theirs:
        return True
    return False if _EXCHANGES[ours][0] == _EXCHANGES[theirs][0] == "US" else None


def plan(claim: Claim) -> list[Call]:
    field = (claim.facts.get("field") or "").strip()
    name = (claim.facts.get("name") or "").strip()
    ticker = (claim.facts.get("ticker") or "").strip().upper()

    if field in {"country", "legal_status"}:
        if not name:
            return []
        return [
            Call(
                route_id="gleif:get:/lei-records",
                query={"filter[entity.legalName]": name, "page[size]": 5},
            )
        ]

    if field in {"exchange", "industry", "ipo_date", "market_cap"}:
        if not ticker:
            return []
        return [Call(route_id="finnhub:get:/stock/profile2", query={"symbol": ticker})]

    if field == "stock_price":
        if not ticker:
            return []
        # The profile says whose price this is, and in which currency.
        return [
            Call(route_id="finnhub:get:/quote", query={"symbol": ticker}),
            Call(route_id="finnhub:get:/stock/profile2", query={"symbol": ticker}),
        ]

    return []


def _unclear(source: str, why: str, url: str, quote: str = "") -> list[Evidence]:
    return [
        Evidence(
            source=source,
            url=url,
            quote=quote,
            stance="unclear",
            why=why,
        )
    ]


def _gleif_legal_name(record: dict[str, Any]) -> str:
    attrs = record.get("attributes")
    if not isinstance(attrs, dict):
        return ""
    entity = attrs.get("entity")
    if not isinstance(entity, dict):
        return ""
    legal_name = entity.get("legalName")
    if isinstance(legal_name, dict):
        name = legal_name.get("name")
        return name if isinstance(name, str) else ""
    return legal_name if isinstance(legal_name, str) else ""


def _gleif_field_value(record: dict[str, Any], field: str) -> tuple[str, str] | None:
    attrs = record.get("attributes")
    if not isinstance(attrs, dict):
        return None
    entity = attrs.get("entity")
    if not isinstance(entity, dict):
        return None

    if field == "country":
        addr = entity.get("legalAddress")
        country = addr.get("country") if isinstance(addr, dict) else None
        if not isinstance(country, str) or not country.strip():
            country = entity.get("jurisdiction")
        if isinstance(country, str) and country.strip():
            val = country.strip()
            return val, f"country: {val}"
        return None

    if field == "legal_status":
        status = entity.get("status")
        if isinstance(status, str) and status.strip():
            val = status.strip()
            return val, f"status: {val}"
        return None

    return None


def _main_office(record: dict[str, Any]) -> str | None:
    attrs = record.get("attributes")
    entity = attrs.get("entity") if isinstance(attrs, dict) else None
    address = entity.get("headquartersAddress") if isinstance(entity, dict) else None
    country = address.get("country") if isinstance(address, dict) else None
    return country_code(country) if isinstance(country, str) else None


def _wrong_company(claim: Claim, profile: dict[str, Any]) -> list[Evidence] | None:
    name, actual = (claim.facts.get("name") or "").strip(), profile.get("name")
    if not name or not isinstance(actual, str) or not actual or _same_company(name, actual):
        return None
    return _unclear(
        FINNHUB_SOURCE,
        f"This ticker belongs to {actual}, which we couldn't match to {name}.",
        FINNHUB_URL,
        quote=f"name: {actual}",
    )


def _read_gleif(claim: Claim, result: CallResult, field: str) -> list[Evidence]:
    if _is_negated(claim):
        return _unclear(
            GLEIF_SOURCE,
            "This claim is negated, so we can't settle it from a direct field match.",
            GLEIF_URL,
        )
    name = (claim.facts.get("name") or "").strip()
    value = (claim.facts.get("value") or "").strip()
    if not name or not value:
        return _unclear(GLEIF_SOURCE, "Company claim is missing name or value.", GLEIF_URL)

    if not result.ok:
        status_note = f"HTTP {result.status}" if result.status is not None else "a request error"
        return _unclear(GLEIF_SOURCE, f"GLEIF could not be reached ({status_note}).", GLEIF_URL)

    body = result.body
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        return _unclear(GLEIF_SOURCE, "GLEIF returned no company records.", GLEIF_URL)

    records = [r for r in body["data"] if isinstance(r, dict)]
    if not records:
        return _unclear(GLEIF_SOURCE, "GLEIF returned no matching company records.", GLEIF_URL)

    wanted_exact = fold(name)
    wanted_core = _strip_suffixes(name)

    exact_matches = [r for r in records if fold(_gleif_legal_name(r)) == wanted_exact]
    matched = exact_matches or [
        r for r in records if _strip_suffixes(_gleif_legal_name(r)) == wanted_core
    ]
    if not matched:
        return _unclear(
            GLEIF_SOURCE,
            f"No GLEIF record had an exact legal name match for {name}.",
            GLEIF_URL,
        )

    extracted: list[tuple[dict[str, Any], str, str]] = []
    for rec in matched:
        pair = _gleif_field_value(rec, field)
        if pair is not None:
            extracted.append((rec, pair[0], pair[1]))

    if not extracted:
        return _unclear(
            GLEIF_SOURCE, f"Matching GLEIF record(s) did not include {field}.", GLEIF_URL
        )

    distinct_values = {val.upper() for _, val, _ in extracted}
    if len(distinct_values) > 1:
        return _unclear(
            GLEIF_SOURCE,
            f"Multiple matching GLEIF records give different values for {field}.",
            GLEIF_URL,
        )

    rec, actual_val, quote = extracted[0]
    lei_id = rec.get("id")
    url = f"{GLEIF_URL}/#/record/{lei_id}" if isinstance(lei_id, str) and lei_id else GLEIF_URL

    if field == "country":
        ours, theirs = country_code(value), country_code(actual_val)
        matches = None if not ours or not theirs else ours == theirs
        if matches is False and (ours == _main_office(rec) or (ours, theirs) == ("GE", "US")):
            matches = None  # it may mean the head office, or the US state of Georgia
    else:
        matches = _normalize_status(value) == _normalize_status(actual_val)
    if matches is False and not exact_matches:
        matches = None  # a similar name can be another company
    if matches is None:
        return _unclear(
            GLEIF_SOURCE,
            f"GLEIF reports {field} as {actual_val}, which may not rule out {value}.",
            url,
            quote=quote,
        )

    stance = "supports" if matches else "contradicts"
    why = (
        f"GLEIF reports {field} as {actual_val}, matching {value}."
        if matches
        else f"GLEIF reports {field} as {actual_val}, not {value}."
    )
    return [
        Evidence(
            source=GLEIF_SOURCE,
            url=url,
            quote=quote,
            stance=stance,
            why=why,
        )
    ]


def _read_finnhub_profile(claim: Claim, result: CallResult, field: str) -> list[Evidence]:
    if _is_negated(claim):
        return _unclear(
            FINNHUB_SOURCE,
            "This claim is negated, so we can't settle it from a direct field match.",
            FINNHUB_URL,
        )
    value = (claim.facts.get("value") or "").strip()
    if not value:
        return _unclear(FINNHUB_SOURCE, "Company claim is missing the value to check.", FINNHUB_URL)

    if not result.ok:
        status_note = f"HTTP {result.status}" if result.status is not None else "a request error"
        return _unclear(
            FINNHUB_SOURCE, f"Finnhub could not be reached ({status_note}).", FINNHUB_URL
        )

    body = result.body
    if not isinstance(body, dict) or not body:
        return _unclear(FINNHUB_SOURCE, "Finnhub returned no company profile.", FINNHUB_URL)

    wrong = _wrong_company(claim, body)
    if wrong:
        return wrong

    if field == "exchange":
        actual = body.get("exchange")
        if not isinstance(actual, str) or not actual.strip():
            return _unclear(FINNHUB_SOURCE, "Finnhub did not include an exchange.", FINNHUB_URL)
        matches = _compare_exchanges(value, actual)
        if matches is None:
            return _unclear(
                FINNHUB_SOURCE,
                f"Finnhub lists the exchange as {actual}, which may not rule out {value}.",
                FINNHUB_URL,
                quote=f"exchange: {actual}",
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"Finnhub lists the exchange as {actual}."
            if matches
            else f"Finnhub lists the exchange as {actual}, not {value}."
        )
        return [
            Evidence(
                source=FINNHUB_SOURCE,
                url=FINNHUB_URL,
                quote=f"exchange: {actual}",
                stance=stance,
                why=why,
            )
        ]

    if field == "industry":
        actual = body.get("industry")
        if not isinstance(actual, str) or not actual.strip():
            return _unclear(FINNHUB_SOURCE, "Finnhub did not include an industry.", FINNHUB_URL)
        matches = fold(value) == fold(actual) or None  # industries are named many ways
        if matches is None:
            return _unclear(
                FINNHUB_SOURCE,
                f"Finnhub lists the industry as {actual}, which may not rule out {value}.",
                FINNHUB_URL,
                quote=f"industry: {actual}",
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"Finnhub lists the industry as {actual}."
            if matches
            else f"Finnhub lists the industry as {actual}, not {value}."
        )
        return [
            Evidence(
                source=FINNHUB_SOURCE,
                url=FINNHUB_URL,
                quote=f"industry: {actual}",
                stance=stance,
                why=why,
            )
        ]

    if field == "ipo_date":
        actual = body.get("ipo_date")
        if not isinstance(actual, str) or not actual.strip():
            return _unclear(FINNHUB_SOURCE, "Finnhub did not include an IPO date.", FINNHUB_URL)
        ours, theirs = _parse_day(value), _parse_day(actual)
        matches = None if not ours or not theirs else ours == theirs[: len(ours)]
        if matches is None:
            return _unclear(
                FINNHUB_SOURCE,
                f"Finnhub lists the IPO date as {actual}, which we couldn't compare with {value}.",
                FINNHUB_URL,
                quote=f"ipo_date: {actual}",
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"Finnhub lists the IPO date as {actual}."
            if matches
            else f"Finnhub lists the IPO date as {actual}, not {value}."
        )
        return [
            Evidence(
                source=FINNHUB_SOURCE,
                url=FINNHUB_URL,
                quote=f"ipo_date: {actual}",
                stance=stance,
                why=why,
                source_date=actual if len(actual) == 10 else None,
            )
        ]

    if field == "market_cap":
        raw_mc = body.get("market_capitalization")
        if isinstance(raw_mc, bool) or not isinstance(raw_mc, (int, float)) or raw_mc <= 0:
            return _unclear(
                FINNHUB_SOURCE,
                "Finnhub did not include a valid market capitalization.",
                FINNHUB_URL,
            )
        # Finnhub reports market_capitalization in millions of the listing currency.
        actual_full = float(raw_mc) * 1_000_000.0
        quote = f"market_capitalization: {raw_mc}"
        try:
            matches = _compare_money(claim, value, actual_full, body.get("currency"))
        except ValueError:
            return _unclear(
                FINNHUB_SOURCE,
                f"Could not compare claimed market cap {value!r} as a number.",
                FINNHUB_URL,
                quote=quote,
            )
        if matches is None:
            return _unclear(
                FINNHUB_SOURCE,
                f"Finnhub reports {raw_mc} million, which may not rule out {value}.",
                FINNHUB_URL,
                quote=quote,
            )
        stance = "supports" if matches else "contradicts"
        why = (
            f"Finnhub reports market_capitalization of {raw_mc} million, matching {value}."
            if matches
            else f"Finnhub reports market_capitalization of {raw_mc} million, not {value}."
        )
        return [
            Evidence(
                source=FINNHUB_SOURCE,
                url=FINNHUB_URL,
                quote=quote,
                stance=stance,
                why=why,
            )
        ]

    return _unclear(FINNHUB_SOURCE, f"Unsupported company field: {field}.", FINNHUB_URL)


def _read_finnhub_quote(
    claim: Claim, result: CallResult, profile: CallResult | None = None
) -> list[Evidence]:
    value = (claim.facts.get("value") or "").strip()
    if not value:
        return _unclear(FINNHUB_SOURCE, "Company claim is missing the stock price.", FINNHUB_URL)

    if not result.ok:
        status_note = f"HTTP {result.status}" if result.status is not None else "a request error"
        return _unclear(
            FINNHUB_SOURCE, f"Finnhub could not be reached ({status_note}).", FINNHUB_URL
        )

    body = result.body
    if not isinstance(body, dict) or not body:
        return _unclear(FINNHUB_SOURCE, "Finnhub returned no quote data.", FINNHUB_URL)

    price = body.get("current_price")
    if isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 0:
        return _unclear(FINNHUB_SOURCE, "Finnhub did not include a valid stock price.", FINNHUB_URL)

    ts = body.get("timestamp")
    source_date: str | None = None
    if isinstance(ts, (int, float)) and not isinstance(ts, bool) and ts > 0:
        try:
            source_date = datetime.fromtimestamp(ts, tz=UTC).strftime("%Y-%m-%d")
        except (OSError, OverflowError, ValueError):
            source_date = None

    about = profile.body if profile and profile.ok and isinstance(profile.body, dict) else {}
    wrong = _wrong_company(claim, about)
    if wrong:
        return wrong

    quote = f"current_price: {price}"
    try:
        matches = _compare_money(claim, value, float(price), about.get("currency"))
    except ValueError:
        return _unclear(
            FINNHUB_SOURCE,
            f"Could not compare claimed stock price {value!r} as a number.",
            FINNHUB_URL,
            quote=quote,
        )

    if matches is None:
        return _unclear(
            FINNHUB_SOURCE,
            f"Finnhub reports a current price of {price}, which may not rule out {value}.",
            FINNHUB_URL,
            quote=quote,
        )
    stance = "supports" if matches else "contradicts"
    why = (
        f"Finnhub reports a current price of {price}, matching {value}."
        if matches
        else f"Finnhub reports a current price of {price}, not {value}."
    )
    return [
        Evidence(
            source=FINNHUB_SOURCE,
            url=FINNHUB_URL,
            quote=quote,
            stance=stance,
            why=why,
            source_date=source_date,
        )
    ]


def read(claim: Claim, results: list[CallResult]) -> list[Evidence]:
    field = (claim.facts.get("field") or "").strip()
    if not field:
        return _unclear(GLEIF_SOURCE, "Company claim is missing the field to check.", GLEIF_URL)
    if not results:
        source = GLEIF_SOURCE if field in {"country", "legal_status"} else FINNHUB_SOURCE
        url = GLEIF_URL if source == GLEIF_SOURCE else FINNHUB_URL
        return _unclear(source, f"No {source} response was received.", url)

    result = results[0]
    if field in {"country", "legal_status"}:
        return _read_gleif(claim, result, field)
    if field == "stock_price":
        return _read_finnhub_quote(claim, result, results[1] if len(results) > 1 else None)
    return _read_finnhub_profile(claim, result, field)

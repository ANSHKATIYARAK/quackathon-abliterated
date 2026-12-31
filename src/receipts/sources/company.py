"""GLEIF and Finnhub company data source."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from receipts.contracts import Call, CallResult, Claim, Evidence
from receipts.sources.numbers import same_number

GLEIF_SOURCE = "GLEIF"
GLEIF_URL = "https://search.gleif.org"
FINNHUB_SOURCE = "Finnhub"
FINNHUB_URL = "https://finnhub.io"

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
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

_COUNTRY_ALIASES: dict[str, str] = {
    "in": "IN",
    "ind": "IN",
    "india": "IN",
    "us": "US",
    "usa": "US",
    "united states": "US",
    "united states of america": "US",
    "gb": "GB",
    "uk": "GB",
    "united kingdom": "GB",
    "great britain": "GB",
    "britain": "GB",
    "england": "GB",
    "ca": "CA",
    "canada": "CA",
    "de": "DE",
    "germany": "DE",
    "fr": "FR",
    "france": "FR",
    "jp": "JP",
    "japan": "JP",
    "cn": "CN",
    "china": "CN",
    "au": "AU",
    "australia": "AU",
    "sg": "SG",
    "singapore": "SG",
    "nl": "NL",
    "netherlands": "NL",
    "the netherlands": "NL",
    "ch": "CH",
    "switzerland": "CH",
    "se": "SE",
    "sweden": "SE",
    "ie": "IE",
    "ireland": "IE",
    "kr": "KR",
    "south korea": "KR",
    "korea": "KR",
    "br": "BR",
    "brazil": "BR",
    "mx": "MX",
    "mexico": "MX",
    "es": "ES",
    "spain": "ES",
    "it": "IT",
    "italy": "IT",
    "hk": "HK",
    "hong kong": "HK",
    "tw": "TW",
    "taiwan": "TW",
    "il": "IL",
    "israel": "IL",
    "fi": "FI",
    "finland": "FI",
    "dk": "DK",
    "denmark": "DK",
    "no": "NO",
    "norway": "NO",
    "be": "BE",
    "belgium": "BE",
    "at": "AT",
    "austria": "AT",
    "nz": "NZ",
    "new zealand": "NZ",
    "za": "ZA",
    "south africa": "ZA",
    "ae": "AE",
    "uae": "AE",
    "united arab emirates": "AE",
    "sa": "SA",
    "saudi arabia": "SA",
}

_EXCHANGE_ALIASES: dict[str, set[str]] = {
    "nasdaq": {"nasdaq"},
    "nyse": {"nyse", "new york stock exchange"},
    "lse": {"lse", "london stock exchange"},
    "nse": {"nse", "national stock exchange"},
    "bse": {"bse", "bombay stock exchange"},
    "tse": {"tse", "tokyo stock exchange", "toronto stock exchange"},
}


def _norm(text: str) -> str:
    return _NON_ALNUM_RE.sub(" ", text.lower()).strip()


def _strip_suffixes(text: str) -> str:
    tokens = _norm(text).split()
    while len(tokens) > 1 and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def _normalize_country(text: str) -> str:
    key = _norm(text)
    if key in _COUNTRY_ALIASES:
        return _COUNTRY_ALIASES[key]
    return key.upper()


def _normalize_status(text: str) -> str:
    key = _norm(text)
    if key in {"active", "operating", "open"}:
        return "ACTIVE"
    if key in {"inactive", "dissolved", "defunct", "closed", "liquidated"}:
        return "INACTIVE"
    return key.upper()


def _exchange_matches(claimed: str, actual: str) -> bool:
    c_norm = _norm(claimed)
    a_norm = _norm(actual)
    if not c_norm or not a_norm:
        return False
    if c_norm == a_norm:
        return True
    a_tokens = set(a_norm.split())
    if c_norm in a_tokens:
        return True
    for alias, targets in _EXCHANGE_ALIASES.items():
        if (c_norm == alias or c_norm in targets) and any(t in a_norm for t in targets):
            return True
    return False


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
        return [Call(route_id="finnhub:get:/quote", query={"symbol": ticker})]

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


def _read_gleif(claim: Claim, result: CallResult, field: str) -> list[Evidence]:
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

    wanted_exact = _norm(name)
    wanted_core = _strip_suffixes(name)

    exact_matches = [r for r in records if _norm(_gleif_legal_name(r)) == wanted_exact]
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
        matches = _normalize_country(value) == _normalize_country(actual_val)
    else:
        matches = _normalize_status(value) == _normalize_status(actual_val)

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

    if field == "exchange":
        actual = body.get("exchange")
        if not isinstance(actual, str) or not actual.strip():
            return _unclear(FINNHUB_SOURCE, "Finnhub did not include an exchange.", FINNHUB_URL)
        matches = _exchange_matches(value, actual)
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
        matches = _norm(value) == _norm(actual)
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
        claimed_clean = value.strip()
        if re.fullmatch(r"\d{4}", claimed_clean):
            matches = actual.startswith(claimed_clean)
        else:
            matches = claimed_clean == actual.strip()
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
            matches = same_number(value, actual_full, live=True)
        except ValueError:
            return _unclear(
                FINNHUB_SOURCE,
                f"Could not compare claimed market cap {value!r} as a number.",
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


def _read_finnhub_quote(claim: Claim, result: CallResult) -> list[Evidence]:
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

    quote = f"current_price: {price}"
    try:
        matches = same_number(value, float(price), live=True)
    except ValueError:
        return _unclear(
            FINNHUB_SOURCE,
            f"Could not compare claimed stock price {value!r} as a number.",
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
        return _read_finnhub_quote(claim, result)
    return _read_finnhub_profile(claim, result, field)

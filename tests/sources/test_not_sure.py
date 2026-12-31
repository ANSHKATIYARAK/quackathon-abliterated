"""When a source doesn't settle a claim, the answer is unclear. Real matches still count."""

import copy
import json
from pathlib import Path

import pytest

from receipts.contracts import CallResult, Claim
from receipts.sources import company, currency, package, paper
from receipts.sources.countries import country_code
from receipts.sources.numbers import same_number

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "api"
SOURCES = {"company": company, "currency": currency, "package": package, "paper": paper}
DOI = "10.1038/nature14539"


def body(name: str):
    return json.loads((SAMPLES / f"{name}.json").read_text("utf-8"))["response"]["body"]


def check(kind: str, facts: dict[str, str], *bodies, text: str = "A claim", status: int = 200):
    """Plan the calls, answer them with `bodies`, and return the one piece of evidence."""
    claim = Claim(id="c1", text=text, start=0, end=len(text), kind=kind, facts=facts)
    calls = SOURCES[kind].plan(claim)
    assert calls
    results = [
        CallResult(call=call, ok=status == 200, status=status, body=answer)
        for call, answer in zip(calls, bodies, strict=False)
    ]
    evidence = SOURCES[kind].read(claim, results)
    assert len(evidence) == 1
    return evidence[0]


# Packages


def safe(name: str, version: str = "") -> dict[str, str]:
    facts = {"name": name, "ecosystem": "npm", "field": "vulnerable", "value": "false"}
    return facts | ({"version": version} if version else {})


def test_a_package_that_does_not_exist_is_never_called_safe() -> None:
    missing = body("package_registry_not_found")
    assert check("package", safe("@acme-internal/billing-core", "0.4.2"), {}, missing).stance == (
        "unclear"
    )
    assert check("package", safe("left-pad", "1.3.0"), {}).stance == "unclear"
    assert check("package", safe("left-pad", "1.3.0"), {}, "cut off").stance == "unclear"
    found = body("package_registry_left_pad")
    assert check("package", safe("left-pad", "1.3.0"), {}, found).stance == "supports"


def test_old_problems_do_not_settle_a_claim_without_a_version() -> None:
    problems = body("package_osv_lodash_4_17_15")
    assert check("package", safe("lodash"), problems).stance == "unclear"
    assert check("package", safe("lodash", "4.17.15"), problems).stance == "contradicts"


@pytest.mark.parametrize(
    ("claimed", "tag", "stance"),
    [
        ("19", "v19.2.3", "supports"),
        ("19.2", "v19.2.3", "supports"),
        ("v19.2.3", "19.2.3", "supports"),
        ("1.2.0", "1.2", "supports"),
        ("1.2.3", "vite@1.2.3", "supports"),
        ("1.2.3", "release-1.2.3", "supports"),
        ("19", "v18.3.1", "contradicts"),
        ("1", "v19.2.3", "contradicts"),
        ("19.2.30", "v19.2.3", "contradicts"),
        ("1.2.3", "plugin-legacy@4.0.0", "unclear"),
        ("1", "v2.0.0-beta.1", "unclear"),
        ("Bookworm", "v12.1", "unclear"),
    ],
)
def test_versions(claimed: str, tag: str, stance: str) -> None:
    facts = {"repo": "a/b", "field": "latest_version", "value": claimed}
    assert check("package", facts, {"tag_name": tag}).stance == stance


@pytest.mark.parametrize(
    ("claimed", "spdx", "stance"),
    [
        ("BSD", "BSD-3-Clause", "supports"),
        ("BSD 3-Clause", "BSD-3-Clause", "supports"),
        ("BSD-2-Clause", "BSD-3-Clause", "contradicts"),
        ("Apache License, Version 2.0", "Apache-2.0", "supports"),
        ("Apache", "Apache-2.0", "supports"),
        ("GPLv3", "GPL-3.0", "supports"),
        ("GPLv2", "GPL-3.0", "contradicts"),
        ("LGPL", "GPL-3.0", "contradicts"),
        ("MIT", "BSD-3-Clause", "contradicts"),
        ("MIT License", "MIT", "supports"),
        ("MIT or Apache-2.0", "MIT", "unclear"),
        ("a permissive license", "MIT", "unclear"),
    ],
)
def test_licenses(claimed: str, spdx: str, stance: str) -> None:
    facts = {"repo": "a/b", "field": "license", "value": claimed}
    assert check("package", facts, {"license": {"spdx_id": spdx, "name": spdx}}).stance == stance


# Papers


def test_a_doi_must_belong_to_the_claimed_title() -> None:
    work = body("paper_openalex_doi")
    facts = {"title": "Quantum cats in space", "doi": DOI, "field": "exists", "value": "true"}
    evidence = check("paper", facts, work)
    assert evidence.stance == "unclear"
    assert evidence.quote == "Deep learning"
    assert evidence.warnings
    assert check("paper", facts | {"title": "Deep Learning"}, work).stance == "supports"


@pytest.mark.parametrize(
    ("claimed", "stance"),
    [
        ("G. Hinton", "supports"),
        ("LeCun, Y.", "supports"),
        ("LeCun", "supports"),
        ("Yann LeCun and Geoffrey Hinton", "supports"),
        ("LeCun et al.", "supports"),
        ("Geoff Hinton", "unclear"),
        ("Yann Le Cun", "unclear"),
        ("Y. L.", "unclear"),
        ("Alan Turing", "contradicts"),
    ],
)
def test_author_names(claimed: str, stance: str) -> None:
    facts = {"doi": DOI, "field": "author", "value": claimed}
    assert check("paper", facts, body("paper_openalex_doi")).stance == stance


def test_accents_and_shortened_author_lists() -> None:
    work = copy.deepcopy(body("paper_openalex_doi"))
    work["authorships"] = [{"author": {"display_name": "Jürgen Müller"}}]
    facts = {"doi": DOI, "field": "author", "value": "Jurgen Muller"}
    assert check("paper", facts, work).stance == "supports"
    work["is_authors_truncated"] = True
    assert check("paper", facts | {"value": "Alan Turing"}, work).stance == "unclear"


@pytest.mark.parametrize(
    ("claimed", "actual", "kind", "stance"),
    [
        ("arXiv", "arXiv (Cornell University)", "repository", "supports"),
        ("NeurIPS", "arXiv (Cornell University)", "repository", "unclear"),
        ("Nature", "Nature Communications", "journal", "unclear"),
        ("PNAS", "Proceedings of the National Academy of Sciences", "journal", "unclear"),
        ("Science", "Nature", "journal", "contradicts"),
    ],
)
def test_venues(claimed: str, actual: str, kind: str, stance: str) -> None:
    work = copy.deepcopy(body("paper_openalex_doi"))
    work["primary_location"] = {"source": {"display_name": actual, "type": kind}}
    work["locations"] = []
    assert check("paper", {"doi": DOI, "field": "venue", "value": claimed}, work).stance == stance


def test_papers_with_the_same_title() -> None:
    one = copy.deepcopy(body("paper_openalex_doi"))
    two = copy.deepcopy(one)
    one["publication_year"], two["publication_year"] = 2015, 2019
    one["cited_by_count"] = two["cited_by_count"] = 100
    facts = {"title": "Deep learning", "field": "year", "value": "2015"}
    assert check("paper", facts, {"results": [one, two]}).stance == "unclear"
    one["cited_by_count"] = 5000
    assert check("paper", facts, {"results": [two, one]}).stance == "supports"
    assert check("paper", facts | {"value": "2001"}, {"results": [one, two]}).stance == (
        "contradicts"
    )


def test_missing_from_openalex_does_not_mean_fake() -> None:
    facts = {"doi": "10.9999/x", "field": "exists", "value": "true"}
    assert check("paper", facts, {}, status=404).stance == "unclear"


def test_a_year_apart_without_a_doi_is_unclear() -> None:
    work = body("paper_openalex_doi")
    facts = {"title": "Deep learning", "field": "year", "value": "2016"}
    assert check("paper", facts, {"results": [work]}).stance == "unclear"
    assert check("paper", facts | {"doi": DOI}, work).stance == "contradicts"


# Companies


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Poland", "PL"),
        ("PL", "PL"),
        ("the Netherlands", "NL"),
        ("Côte d'Ivoire", "CI"),
        ("Turkey", "TR"),
        ("US-DE", "US"),
        ("England", "GB"),
        ("Bosnia and Herzegovina", "BA"),
        ("Atlantis", None),
        ("California", None),
    ],
)
def test_country_codes(text: str, code: str | None) -> None:
    assert country_code(text) == code


def record(name: str, country: str, office: str | None = None) -> dict:
    entity = {"legalName": {"name": name}, "legalAddress": {"country": country}}
    entity["headquartersAddress"] = {"country": office or country}
    return {"data": [{"id": "X", "attributes": {"entity": entity}}]}


@pytest.mark.parametrize(
    ("value", "answer", "stance"),
    [
        ("Poland", record("Acme", "PL"), "supports"),
        ("Germany", record("Acme", "PL"), "contradicts"),
        ("Germany", record("Acme", "PL", office="DE"), "unclear"),
        ("Atlantis", record("Acme", "PL"), "unclear"),
        ("Georgia", record("Acme", "US"), "unclear"),
        ("Germany", record("Acme GmbH", "PL"), "unclear"),
    ],
)
def test_company_country(value: str, answer: dict, stance: str) -> None:
    facts = {"name": "Acme", "field": "country", "value": value}
    assert check("company", facts, answer).stance == stance


@pytest.mark.parametrize(
    ("claimed", "actual", "stance"),
    [
        ("Tokyo Stock Exchange", "TORONTO STOCK EXCHANGE", "unclear"),
        ("Tokyo Stock Exchange", "TOKYO STOCK EXCHANGE-TOKYO PRO MARKET", "supports"),
        ("NSE", "NEW YORK STOCK EXCHANGE, INC.", "unclear"),
        ("NASDAQ", "NEW YORK STOCK EXCHANGE, INC.", "contradicts"),
    ],
)
def test_exchanges(claimed: str, actual: str, stance: str) -> None:
    facts = {"ticker": "X", "field": "exchange", "value": claimed}
    assert check("company", facts, {"exchange": actual}).stance == stance


@pytest.mark.parametrize(
    ("field", "value", "stance"),
    [
        ("industry", "consumer electronics", "unclear"),
        ("ipo_date", "1980-12", "supports"),
        ("ipo_date", "December 1980", "supports"),
        ("ipo_date", "December 12, 1980", "supports"),
        ("ipo_date", "12th December 1980", "supports"),
        ("ipo_date", "January 1980", "contradicts"),
        ("ipo_date", "the eighties", "unclear"),
        ("market_cap", "₹440 trillion", "unclear"),
        ("market_cap", "5 trillion dollars", "supports"),
        ("market_cap", "USD 5 trillion", "supports"),
        ("market_cap", "$4.5 trillion", "unclear"),
        ("market_cap", "$5 billion", "contradicts"),
    ],
)
def test_company_profile(field: str, value: str, stance: str) -> None:
    facts = {"name": "Apple", "ticker": "AAPL", "field": field, "value": value}
    assert check("company", facts, body("company_finnhub_profile_aapl")).stance == stance


def test_a_wrong_ticker_or_an_old_date_settles_nothing() -> None:
    profile, price = body("company_finnhub_profile_aapl"), body("company_finnhub_quote_aapl")
    facts = {"name": "Appian", "ticker": "AAPL", "field": "exchange", "value": "NASDAQ"}
    assert check("company", facts, profile).stance == "unclear"
    facts = {"name": "Apple", "ticker": "AAPL", "field": "stock_price", "value": "$340"}
    assert check("company", facts, price, profile).stance == "supports"
    assert check("company", facts | {"name": "Appian"}, price, profile).stance == "unclear"
    assert check("company", facts | {"value": "₹340"}, price, profile).stance == "unclear"
    old = "Apple traded at $340 in 2021."
    assert check("company", facts, price, profile, text=old).stance == "unclear"


# Currency


def rate(base: str, quote: str, day: str) -> list[dict]:
    return [{"base": base, "quote": quote, "rate": 71.342, "date": day}]


@pytest.mark.parametrize(
    ("answer", "stance"),
    [
        (rate("USD", "INR", "2020-01-02"), "supports"),
        (rate("USD", "INR", "2019-12-31"), "supports"),
        (rate("USD", "INR", "2019-12-20"), "unclear"),
        (rate("USD", "INR", "2026-12-31"), "unclear"),
        (rate("EUR", "INR", "2020-01-02"), "unclear"),
        (rate("INR", "USD", "2020-01-02"), "unclear"),
        ([{"rate": 71.342, "date": "2020-01-02"}], "unclear"),
        ([], "unclear"),
    ],
)
def test_rates_need_the_same_pair_and_day(answer: list, stance: str) -> None:
    facts = {"base": "USD", "quote": "INR", "date": "2020-01-02", "value": "71.34"}
    assert check("currency", facts, answer).stance == stance


def test_a_vague_date_is_not_looked_up() -> None:
    facts = {"base": "USD", "quote": "INR", "date": "2020", "value": "71.34"}
    claim = Claim(id="c1", text="x", start=0, end=1, kind="currency", facts=facts)
    assert currency.plan(claim) == []


# Produck cuts big replies at 50,000 characters, which leaves broken JSON text.


@pytest.mark.parametrize(
    ("kind", "facts"),
    [
        ("package", safe("lodash", "4.17.15")),
        ("package", {"repo": "a/b", "field": "license", "value": "MIT"}),
        ("paper", {"doi": DOI, "field": "year", "value": "2015"}),
        ("paper", {"title": "Deep learning", "field": "year", "value": "2015"}),
        ("company", {"name": "Acme", "field": "country", "value": "India"}),
        ("company", {"ticker": "AAPL", "field": "exchange", "value": "NASDAQ"}),
        ("company", {"ticker": "AAPL", "field": "stock_price", "value": "340"}),
        ("currency", {"base": "USD", "quote": "INR", "value": "71.34"}),
    ],
)
@pytest.mark.parametrize("answer", ['{"data": {"cut o', None, 7, [], ["x"], [None], {}])
def test_unexpected_replies_are_unclear(kind: str, facts: dict, answer: object) -> None:
    assert check(kind, facts, answer, answer).stance == "unclear"


# GitHub limits Produck's shared address, so the public page is the backup.


@pytest.mark.parametrize(
    ("facts", "sample", "stance", "quote"),
    [
        ({"field": "license", "value": "MIT"}, "flask", "contradicts", "BSD-3-Clause license"),
        ({"field": "license", "value": "BSD"}, "flask", "supports", "BSD-3-Clause license"),
        ({"field": "exists", "value": "true"}, "flask", "supports", "GitHub - pallets/flask"),
        ({"field": "stars", "value": "500"}, "flask", "contradicts", "stars"),
        ({"field": "latest_version", "value": "3"}, "flask_release", "supports", "Release 3."),
        ({"field": "exists", "value": "true"}, "not_found", "contradicts", "Page not found"),
        ({"field": "license", "value": "MIT"}, "not_found", "unclear", ""),
    ],
)
def test_github_page_is_the_backup(facts: dict, sample: str, stance: str, quote: str) -> None:
    repo = "facebook/this-repo-does-not-exist-xyz" if sample == "not_found" else "pallets/flask"
    claim = Claim(id="c1", text="x", start=0, end=1, kind="package", facts=facts | {"repo": repo})
    limited = CallResult(call=package.plan(claim)[0], ok=False, status=403)
    [call] = package.backup(claim, [limited])
    page = CallResult(call=call, ok=True, status=200, body=body(f"package_page_{sample}"))
    [evidence] = package.read(claim, [page])
    assert evidence.stance == stance
    assert quote in evidence.quote
    for broken in ("cut off", None, {}, {"data": {}}):
        reply = CallResult(call=call, ok=True, status=200, body=broken)
        assert package.read(claim, [reply])[0].stance == "unclear"


def test_no_backup_when_github_answered() -> None:
    facts = {"repo": "a/b", "field": "exists", "value": "true"}
    claim = Claim(id="c1", text="x", start=0, end=1, kind="package", facts=facts)
    [call] = package.plan(claim)
    assert package.backup(claim, [CallResult(call=call, ok=True, status=200, body={})]) == []
    assert package.backup(claim, [CallResult(call=call, ok=False, status=404)]) == []


@pytest.mark.parametrize(
    ("claimed", "actual", "matches"),
    [
        ("over 100,000", 251_700, True),
        ("more than 900k", 251_700, False),
        ("at least 5 million", 5_000_000, True),
        ("under 80", 95.0, False),
        ("less than $4 trillion", 3.1e12, True),
        ("100k+", 251_700, True),
        ("at most 10", 12, False),
        (">= 10", 10, True),
    ],
)
def test_numbers_with_a_limit(claimed: str, actual: float, matches: bool) -> None:
    assert same_number(claimed, actual, live=True) is matches


def test_a_live_number_just_past_its_limit_is_too_close_to_call() -> None:
    with pytest.raises(ValueError, match="too close"):
        same_number("over 100,000", 99_000, live=True)
    assert same_number("over 100,000", 99_000) is False
    with pytest.raises(ValueError, match="parse"):
        same_number("over the moon", 5)


def test_github_page_request_leaves_out_the_big_parts() -> None:
    facts = {"repo": "facebook/react", "field": "stars", "value": "over 200,000"}
    claim = Claim(id="c1", text="x", start=0, end=1, kind="package", facts=facts)
    [call] = package.backup(claim, [CallResult(call=package.plan(claim)[0], ok=False, status=403)])
    assert {"table", "article"} <= set(call.body["excludeTags"])


@pytest.mark.parametrize("marked", [True, False])
def test_a_denied_value_is_only_compared_when_the_engine_knows_it_is_denied(marked: bool) -> None:
    text = 'The paper "Deep learning" was not published in 2015.'
    facts = {"doi": DOI, "field": "year", "value": "2015"} | ({"negated": "true"} if marked else {})
    work = {"id": "https://openalex.org/W1", "title": "Deep learning", "publication_year": 2015}
    # The engine turns "supports" into "contradicts" for claims marked as negated.
    assert check("paper", facts, work, text=text).stance == ("supports" if marked else "unclear")
    claim = Claim(id="c1", text="Apple is not in France", start=0, end=1, kind="company", facts={})
    assert company._is_negated(claim) is True
    claim.facts["negated"] = "true"
    assert company._is_negated(claim) is False

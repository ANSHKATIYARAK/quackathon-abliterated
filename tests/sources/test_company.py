"""Tests for receipts.sources.company using recorded samples."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from receipts.contracts import Call, CallResult, Claim
from receipts.sources import company

SAMPLES = Path(__file__).resolve().parents[2] / "samples" / "api"


def _load_sample(name: str) -> tuple[Call, CallResult]:
    data = json.loads((SAMPLES / name).read_text(encoding="utf-8"))
    req = data["request"]
    resp = data["response"]
    call = Call(
        route_id=req["route_id"],
        path_params=req.get("path_params", {}),
        query=req.get("query", {}),
        body=req.get("body"),
    )
    status = resp.get("status")
    result = CallResult(
        call=call,
        ok=status is not None and 200 <= status < 300,
        status=status,
        body=resp.get("body"),
        latency_ms=resp.get("latency_ms", 0),
    )
    return call, result


def _claim(facts: dict[str, str], text: str = "Company claim") -> Claim:
    return Claim(id="c1", text=text, start=0, end=len(text), kind="company", facts=facts)


def test_plan_routes_and_skips_finnhub_without_ticker() -> None:
    gleif_calls = company.plan(
        _claim({"name": "Infosys Limited", "field": "country", "value": "India"})
    )
    assert len(gleif_calls) == 1
    assert gleif_calls[0].route_id == "gleif:get:/lei-records"

    prof_calls = company.plan(
        _claim({"ticker": "aapl", "field": "market_cap", "value": "$5 trillion"})
    )
    assert len(prof_calls) == 1
    assert prof_calls[0].route_id == "finnhub:get:/stock/profile2"
    assert prof_calls[0].query == {"symbol": "AAPL"}

    quote_calls = company.plan(_claim({"ticker": "AAPL", "field": "stock_price", "value": "340"}))
    assert [c.route_id for c in quote_calls] == [
        "finnhub:get:/quote",
        "finnhub:get:/stock/profile2",
    ]

    # Skip Finnhub when no ticker is present.
    assert (
        company.plan(_claim({"name": "Apple", "field": "market_cap", "value": "$5 trillion"})) == []
    )
    assert company.plan(_claim({"name": "Apple", "field": "stock_price", "value": "340"})) == []


def test_read_gleif_matches_exact_company_ignoring_similar_names() -> None:
    _, result = _load_sample("company_gleif_infosys.json")

    ev_country = company.read(
        _claim({"name": "Infosys", "field": "country", "value": "India"}), [result]
    )
    assert ev_country[0].stance == "supports"
    assert ev_country[0].quote == "country: IN"
    assert "335800TYLGG93MM7PR89" in ev_country[0].url

    ev_wrong_country = company.read(
        _claim({"name": "Infosys Limited", "field": "country", "value": "United Kingdom"}),
        [result],
    )
    assert ev_wrong_country[0].stance == "contradicts"

    ev_status = company.read(
        _claim({"name": "Infosys Limited", "field": "legal_status", "value": "active"}),
        [result],
    )
    assert ev_status[0].stance == "supports"
    assert ev_status[0].quote == "status: ACTIVE"

    ev_unmatched = company.read(
        _claim({"name": "Other Corp", "field": "country", "value": "India"}), [result]
    )
    assert ev_unmatched[0].stance == "unclear"


def test_read_gleif_ambiguous_matches_with_different_answers_return_unclear() -> None:
    call, result = _load_sample("company_gleif_infosys.json")
    body = copy.deepcopy(result.body)
    # Make a second record with the same legal name but a different country.
    body["data"][1]["attributes"]["entity"]["legalName"]["name"] = "INFOSYS LIMITED"
    ambiguous = CallResult(call=call, ok=True, status=200, body=body)

    ev = company.read(
        _claim({"name": "Infosys", "field": "country", "value": "India"}), [ambiguous]
    )
    assert ev[0].stance == "unclear"
    assert "different" in ev[0].why.lower()


def test_read_finnhub_profile_fields_and_market_cap_units() -> None:
    _, result = _load_sample("company_finnhub_profile_aapl.json")

    ev_exch = company.read(
        _claim({"ticker": "AAPL", "field": "exchange", "value": "NASDAQ"}), [result]
    )
    assert ev_exch[0].stance == "supports"
    assert ev_exch[0].quote == "exchange: NASDAQ NMS - GLOBAL MARKET"

    ev_wrong_exch = company.read(
        _claim({"ticker": "AAPL", "field": "exchange", "value": "NYSE"}), [result]
    )
    assert ev_wrong_exch[0].stance == "contradicts"

    ev_ind = company.read(
        _claim({"ticker": "AAPL", "field": "industry", "value": "Technology"}), [result]
    )
    assert ev_ind[0].stance == "supports"

    ev_ipo = company.read(
        _claim({"ticker": "AAPL", "field": "ipo_date", "value": "1980-12-12"}), [result]
    )
    assert ev_ipo[0].stance == "supports"
    assert ev_ipo[0].quote == "ipo_date: 1980-12-12"

    ev_ipo_year = company.read(
        _claim({"ticker": "AAPL", "field": "ipo_date", "value": "1980"}), [result]
    )
    assert ev_ipo_year[0].stance == "supports"

    ev_wrong_ipo = company.read(
        _claim({"ticker": "AAPL", "field": "ipo_date", "value": "1984"}), [result]
    )
    assert ev_wrong_ipo[0].stance == "contradicts"

    # market_capitalization is 4990351.086693 (in millions = ~$4.99 trillion).
    ev_mc = company.read(
        _claim({"ticker": "AAPL", "field": "market_cap", "value": "$5.0 trillion"}), [result]
    )
    assert ev_mc[0].stance == "supports"
    assert ev_mc[0].quote == "market_capitalization: 4990351.086693"

    ev_wrong_mc = company.read(
        _claim({"ticker": "AAPL", "field": "market_cap", "value": "$5 billion"}), [result]
    )
    assert ev_wrong_mc[0].stance == "contradicts"


def test_read_finnhub_quote_supported_and_contradicted() -> None:
    _, result = _load_sample("company_finnhub_quote_aapl.json")

    ev_ok = company.read(
        _claim({"ticker": "AAPL", "field": "stock_price", "value": "$340"}), [result]
    )
    assert ev_ok[0].stance == "supports"
    assert ev_ok[0].quote == "current_price: 339.98"

    ev_wrong = company.read(
        _claim({"ticker": "AAPL", "field": "stock_price", "value": "$200"}), [result]
    )
    assert ev_wrong[0].stance == "contradicts"


def test_read_404_429_missing_facts_and_empty_return_unclear() -> None:
    call = Call(route_id="finnhub:get:/quote", query={"symbol": "AAPL"})
    claim = _claim({"ticker": "AAPL", "field": "stock_price", "value": "340"})

    for status in (404, 429, 500):
        res = CallResult(call=call, ok=False, status=status, body={})
        assert company.read(claim, [res])[0].stance == "unclear"

    for empty_body in ({}, {"current_price": 0}, None, "bad"):
        res = CallResult(call=call, ok=True, status=200, body=empty_body)
        assert company.read(claim, [res])[0].stance == "unclear"

    assert (
        company.read(
            _claim({"ticker": "AAPL", "field": "stock_price"}),
            [CallResult(call=call, ok=True, status=200, body={"current_price": 100})],
        )[0].stance
        == "unclear"
    )


def test_read_negated_ipo_claim_is_unclear() -> None:
    call = Call(route_id="finnhub:get:/stock/profile2", query={"symbol": "AAPL"})
    res = CallResult(
        call=call, ok=True, status=200, body={"name": "Apple Inc", "ipo_date": "1980-12-12"}
    )
    claim = Claim(
        id="c1",
        text="Apple Inc. (AAPL) did not go public in 1980.",
        start=0,
        end=44,
        kind="company",
        facts={"name": "Apple Inc.", "ticker": "AAPL", "field": "ipo_date", "value": "1980"},
    )
    assert company.read(claim, [res])[0].stance == "unclear"


def test_read_gleif_dotted_legal_suffix_matches() -> None:
    gleif_call = Call(
        route_id="gleif:get:/lei-records", query={"filter[entity.legalName]": "CD PROJEKT"}
    )
    pl_res = CallResult(
        call=gleif_call,
        ok=True,
        status=200,
        body={
            "data": [
                {
                    "id": "PL123",
                    "attributes": {
                        "entity": {
                            "legalName": {"name": "CD PROJEKT S.A."},
                            "status": "ACTIVE",
                            "legalAddress": {"country": "PL"},
                        }
                    },
                }
            ]
        },
    )
    assert (
        company.read(
            _claim({"name": "CD PROJEKT", "field": "country", "value": "Poland"}), [pl_res]
        )[0].stance
        == "supports"
    )

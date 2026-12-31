"""Tests for receipts.sources.currency using recorded samples."""

from __future__ import annotations

import json
from pathlib import Path

from receipts.contracts import Call, CallResult, Claim
from receipts.sources import currency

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


def _claim(facts: dict[str, str], text: str = "USD to INR rate") -> Claim:
    return Claim(id="c1", text=text, start=0, end=len(text), kind="currency", facts=facts)


def test_plan_historical_uses_rates_route() -> None:
    claim = _claim(
        {"base": "usd", "quote": "inr", "date": "2020-01-02", "field": "rate", "value": "71.34"}
    )
    calls = currency.plan(claim)
    assert len(calls) == 1
    assert calls[0].route_id == "frankfurter:get:/rates"
    assert calls[0].query == {"base": "USD", "quotes": "INR", "date": "2020-01-02"}


def test_plan_latest_uses_rate_route() -> None:
    claim = _claim({"base": "USD", "quote": "INR", "field": "rate", "value": "93.55"})
    calls = currency.plan(claim)
    assert len(calls) == 1
    assert calls[0].route_id == "frankfurter:get:/rate/{base}/{quote}"
    assert calls[0].path_params == {"base": "USD", "quote": "INR"}


def test_plan_missing_currency_returns_empty() -> None:
    assert currency.plan(_claim({"base": "USD", "field": "rate", "value": "71.34"})) == []


def test_read_historical_supported() -> None:
    _, result = _load_sample("currency_usd_inr_2020_01_02.json")
    claim = _claim(
        {"base": "USD", "quote": "INR", "date": "2020-01-02", "field": "rate", "value": "71.34"}
    )
    ev = currency.read(claim, [result])
    assert len(ev) == 1
    assert ev[0].stance == "supports"
    assert ev[0].quote == "rate: 71.342"
    assert ev[0].source_date == "2020-01-02"
    assert ev[0].warnings == []


def test_read_historical_contradicted() -> None:
    _, result = _load_sample("currency_usd_inr_2020_01_02.json")
    claim = _claim(
        {"base": "USD", "quote": "INR", "date": "2020-01-02", "field": "rate", "value": "75.00"}
    )
    ev = currency.read(claim, [result])
    assert len(ev) == 1
    assert ev[0].stance == "contradicts"
    assert ev[0].quote == "rate: 71.342"


def test_read_latest_supported_with_live_tolerance() -> None:
    _, result = _load_sample("currency_usd_inr_latest.json")
    claim = _claim({"base": "USD", "quote": "INR", "field": "rate", "value": "94"})
    ev = currency.read(claim, [result])
    assert len(ev) == 1
    assert ev[0].stance == "supports"
    assert ev[0].quote == "rate: 93.55"
    assert ev[0].source_date == "2026-12-31"


def test_read_weekend_date_mismatch_adds_warning() -> None:
    _, result = _load_sample("currency_usd_inr_2020_01_02.json")
    claim = _claim(
        {"base": "USD", "quote": "INR", "date": "2020-01-04", "field": "rate", "value": "71.34"}
    )
    ev = currency.read(claim, [result])
    assert len(ev) == 1
    assert ev[0].stance == "supports"
    assert len(ev[0].warnings) == 1
    assert "2020-01-04" in ev[0].warnings[0]
    assert "2020-01-02" in ev[0].warnings[0]


def test_read_missing_facts_returns_unclear() -> None:
    _, result = _load_sample("currency_usd_inr_latest.json")
    ev = currency.read(_claim({"base": "USD", "quote": "INR", "field": "rate"}), [result])
    assert len(ev) == 1
    assert ev[0].stance == "unclear"


def test_read_404_429_and_empty_return_unclear() -> None:
    call = Call(route_id="frankfurter:get:/rates", query={"base": "USD", "quotes": "INR"})
    claim = _claim(
        {"base": "USD", "quote": "INR", "date": "2020-01-02", "field": "rate", "value": "71.34"}
    )

    for status in (404, 429, 500):
        res = CallResult(call=call, ok=False, status=status, body={"message": "error"})
        ev = currency.read(claim, [res])
        assert len(ev) == 1
        assert ev[0].stance == "unclear"

    for empty_body in ([], {}, None, "unexpected"):
        res = CallResult(call=call, ok=True, status=200, body=empty_body)
        ev = currency.read(claim, [res])
        assert len(ev) == 1
        assert ev[0].stance == "unclear"


def test_read_unofficial_street_rate_is_unclear() -> None:
    call = Call(
        route_id="frankfurter:get:/rates",
        query={"base": "USD", "quotes": "INR", "date": "2020-01-02"},
    )
    result = CallResult(
        call=call,
        ok=True,
        status=200,
        body=[{"date": "2020-01-02", "base": "USD", "quote": "INR", "rate": 71.342}],
    )
    claim = Claim(
        id="c1",
        text="The black-market street rate for USD to INR in Bengaluru on 2 January 2020 was 73.10.",
        start=0,
        end=85,
        kind="currency",
        facts={
            "base": "USD",
            "quote": "INR",
            "date": "2020-01-02",
            "field": "rate",
            "value": "73.10",
        },
    )
    assert currency.read(claim, [result])[0].stance == "unclear"

"""Frankfurter currency exchange rate source."""

from __future__ import annotations

from typing import Any

from receipts.contracts import Call, CallResult, Claim, Evidence
from receipts.sources.numbers import same_number

SOURCE = "Frankfurter"
URL = "https://frankfurter.dev"


def plan(claim: Claim) -> list[Call]:
    base = (claim.facts.get("base") or "").strip().upper()
    quote = (claim.facts.get("quote") or "").strip().upper()
    if not base or not quote:
        return []
    date = (claim.facts.get("date") or "").strip()
    if date:
        return [
            Call(
                route_id="frankfurter:get:/rates",
                query={"base": base, "quotes": quote, "date": date},
            )
        ]
    return [
        Call(
            route_id="frankfurter:get:/rate/{base}/{quote}",
            path_params={"base": base, "quote": quote},
        )
    ]


def _unclear(why: str, quote: str = "", source_date: str | None = None) -> list[Evidence]:
    return [
        Evidence(
            source=SOURCE,
            url=URL,
            quote=quote,
            stance="unclear",
            why=why,
            source_date=source_date,
        )
    ]


def _extract_entry(body: Any, base: str, quote: str) -> dict[str, Any] | None:
    if isinstance(body, dict):
        return body if "rate" in body else None
    if isinstance(body, list):
        for item in body:
            if not isinstance(item, dict) or "rate" not in item:
                continue
            item_base = str(item.get("base") or "").upper()
            item_quote = str(item.get("quote") or "").upper()
            if (not item_base or item_base == base) and (not item_quote or item_quote == quote):
                return item
        for item in body:
            if isinstance(item, dict) and "rate" in item:
                return item
    return None


def read(claim: Claim, results: list[CallResult]) -> list[Evidence]:
    base = (claim.facts.get("base") or "").strip().upper()
    quote = (claim.facts.get("quote") or "").strip().upper()
    claimed_value = (claim.facts.get("value") or "").strip()
    claimed_date = (claim.facts.get("date") or "").strip()

    if not base or not quote or not claimed_value:
        return _unclear("Currency claim is missing base, quote, or value.")

    if not results:
        return _unclear("No Frankfurter response was received.")

    result = results[0]
    if not result.ok:
        status_note = f"HTTP {result.status}" if result.status is not None else "a request error"
        return _unclear(f"Frankfurter could not be reached ({status_note}).")

    entry = _extract_entry(result.body, base, quote)
    if entry is None:
        return _unclear("Frankfurter returned no exchange rate data.")

    rate = entry.get("rate")
    if isinstance(rate, bool) or not isinstance(rate, (int, float)):
        return _unclear("Frankfurter returned a non-numeric exchange rate.")

    returned_date = entry.get("date")
    source_date = returned_date if isinstance(returned_date, str) and returned_date else None

    warnings: list[str] = []
    if claimed_date and source_date and source_date != claimed_date:
        warnings.append(
            f"No rate was published on {claimed_date}; Frankfurter returned {source_date}."
        )

    raw_quote = f"rate: {rate}"
    try:
        matches = same_number(claimed_value, float(rate), live=not bool(claimed_date))
    except ValueError:
        return _unclear(
            f"Could not compare claimed rate {claimed_value!r} as a number.",
            quote=raw_quote,
            source_date=source_date,
        )

    if matches:
        return [
            Evidence(
                source=SOURCE,
                url=URL,
                quote=raw_quote,
                stance="supports",
                why=f"Frankfurter reports {rate} for {base}/{quote}, matching {claimed_value}.",
                source_date=source_date,
                warnings=warnings,
            )
        ]

    return [
        Evidence(
            source=SOURCE,
            url=URL,
            quote=raw_quote,
            stance="contradicts",
            why=f"Frankfurter reports {rate} for {base}/{quote}, not {claimed_value}.",
            source_date=source_date,
            warnings=warnings,
        )
    ]

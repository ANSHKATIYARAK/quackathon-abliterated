"""Tests for receipts.sources.paper using recorded samples."""

from __future__ import annotations

import json
from pathlib import Path

from receipts.contracts import Call, CallResult, Claim
from receipts.sources import paper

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


def _claim(facts: dict[str, str], text: str = "Paper claim") -> Claim:
    return Claim(id="c1", text=text, start=0, end=len(text), kind="paper", facts=facts)


def test_plan_with_doi_normalizes_to_url() -> None:
    calls = paper.plan(_claim({"doi": "10.1038/nature14539", "field": "year", "value": "2015"}))
    assert len(calls) == 1
    assert calls[0].route_id == "openalex:get:/works/{id}"
    assert calls[0].path_params == {"id": "https://doi.org/10.1038/nature14539"}


def test_plan_with_title_uses_search() -> None:
    calls = paper.plan(
        _claim({"title": "Attention Is All You Need", "field": "year", "value": "2017"})
    )
    assert len(calls) == 1
    assert calls[0].route_id == "openalex:get:/works"
    assert calls[0].query["search"] == "Attention Is All You Need"
    assert "per-page" in calls[0].query


def test_plan_missing_doi_and_title_returns_empty() -> None:
    assert paper.plan(_claim({"field": "year", "value": "2015"})) == []


def test_read_doi_fields_supported_and_contradicted() -> None:
    _, result = _load_sample("paper_openalex_doi.json")

    ev_year = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "year", "value": "2015"}), [result]
    )
    assert ev_year[0].stance == "supports"
    assert ev_year[0].quote == "publication_year: 2015"
    assert ev_year[0].warnings == []

    ev_wrong_year = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "year", "value": "2016"}), [result]
    )
    assert ev_wrong_year[0].stance == "contradicts"

    ev_author = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "author", "value": "Geoffrey Hinton"}),
        [result],
    )
    assert ev_author[0].stance == "supports"
    assert ev_author[0].quote == "Geoffrey E. Hinton"

    ev_wrong_author = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "author", "value": "Alan Turing"}),
        [result],
    )
    assert ev_wrong_author[0].stance == "contradicts"

    ev_venue = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "venue", "value": "Nature"}), [result]
    )
    assert ev_venue[0].stance == "supports"
    assert ev_venue[0].quote == "Nature"

    ev_wrong_venue = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "venue", "value": "Science"}), [result]
    )
    assert ev_wrong_venue[0].stance == "contradicts"

    ev_cited = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "cited_by", "value": "118,000"}), [result]
    )
    assert ev_cited[0].stance == "supports"
    assert ev_cited[0].quote == "cited_by_count: 118085"

    ev_retracted = paper.read(
        _claim({"doi": "10.1038/nature14539", "field": "retracted", "value": "false"}), [result]
    )
    assert ev_retracted[0].stance == "supports"
    assert ev_retracted[0].quote == "is_retracted: false"


def test_read_search_requires_title_match() -> None:
    _, result = _load_sample("paper_openalex_attention.json")

    ev_match = paper.read(
        _claim({"title": "Attention Is All You Need", "field": "year", "value": "2017"}), [result]
    )
    assert ev_match[0].stance == "supports"
    assert ev_match[0].quote == "publication_year: 2017"

    ev_venue = paper.read(
        _claim({"title": "Attention Is All You Need", "field": "venue", "value": "NeurIPS"}),
        [result],
    )
    assert ev_venue[0].stance == "supports"

    ev_mismatch = paper.read(
        _claim({"title": "Attention Is Not All You Need", "field": "year", "value": "2017"}),
        [result],
    )
    assert ev_mismatch[0].stance == "unclear"


def test_read_retracted_paper_always_adds_warning() -> None:
    _, result = _load_sample("paper_retracted.json")
    title = "Pluripotency of mesenchymal stem cells derived from adult marrow"

    ev_year = paper.read(_claim({"title": title, "field": "year", "value": "2002"}), [result])
    assert ev_year[0].stance == "supports"
    assert paper.RETRACTION_WARNING in ev_year[0].warnings

    ev_not_retracted = paper.read(
        _claim({"title": title, "field": "retracted", "value": "false"}), [result]
    )
    assert ev_not_retracted[0].stance == "contradicts"
    assert paper.RETRACTION_WARNING in ev_not_retracted[0].warnings


def test_read_doi_404_means_not_found() -> None:
    _, result = _load_sample("paper_openalex_not_found.json")
    ev_exists = paper.read(
        _claim(
            {"doi": "10.9999/does.not.exist.12345", "field": "exists", "value": "true"},
            text="This DOI is in OpenAlex",
        ),
        [result],
    )
    assert ev_exists[0].stance == "contradicts"
    assert "not found" in ev_exists[0].why.lower()

    ev_not_exists = paper.read(
        _claim(
            {"doi": "10.9999/does.not.exist.12345", "field": "exists", "value": "false"},
            text="This DOI is in OpenAlex",
        ),
        [result],
    )
    assert ev_not_exists[0].stance == "supports"

    ev_year = paper.read(
        _claim({"doi": "10.9999/does.not.exist.12345", "field": "year", "value": "2020"}),
        [result],
    )
    assert ev_year[0].stance == "unclear"
    assert "not found" in ev_year[0].why.lower()


def test_read_429_missing_facts_and_empty_return_unclear() -> None:
    call = Call(route_id="openalex:get:/works", query={"search": "Test", "per-page": 5})
    claim = _claim({"title": "Test", "field": "year", "value": "2020"})

    ev_429 = paper.read(claim, [CallResult(call=call, ok=False, status=429, body={})])
    assert ev_429[0].stance == "unclear"

    ev_missing = paper.read(
        _claim({"title": "Test"}), [CallResult(call=call, ok=True, status=200, body={})]
    )
    assert ev_missing[0].stance == "unclear"

    for empty_body in ({}, {"results": []}, None, "bad"):
        ev = paper.read(claim, [CallResult(call=call, ok=True, status=200, body=empty_body)])
        assert ev[0].stance == "unclear"


def test_read_negated_author_claim_is_unclear() -> None:
    _, result = _load_sample("paper_openalex_attention.json")
    claim = Claim(
        id="c1",
        text='The paper "Attention Is All You Need" was not written by Ashish Vaswani.',
        start=0,
        end=71,
        kind="paper",
        facts={
            "title": "Attention Is All You Need",
            "author": "Ashish Vaswani",
            "field": "author",
            "value": "Ashish Vaswani",
        },
    )
    assert paper.read(claim, [result])[0].stance == "unclear"

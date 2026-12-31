"""Tests for receipts.sources.package using recorded samples."""

from __future__ import annotations

import json
from pathlib import Path

from receipts.contracts import Call, CallResult, Claim
from receipts.sources import package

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


def _claim(facts: dict[str, str], text: str = "Package claim") -> Claim:
    return Claim(id="c1", text=text, start=0, end=len(text), kind="package", facts=facts)


def test_plan_osv_and_github_routes() -> None:
    osv_calls = package.plan(
        _claim(
            {
                "name": "lodash",
                "ecosystem": "npm",
                "version": "4.17.15",
                "field": "vulnerable",
                "value": "false",
            }
        )
    )
    assert len(osv_calls) == 2
    assert osv_calls[1].route_id == "firecrawl:post:/scrape"
    assert osv_calls[1].body == {"url": "https://registry.npmjs.org/lodash/4.17.15"}
    assert osv_calls[0].route_id == "osv:post:/v1/query"
    assert osv_calls[0].body == {
        "package": {"name": "lodash", "ecosystem": "npm"},
        "version": "4.17.15",
    }

    rel_calls = package.plan(
        _claim({"repo": "facebook/react", "field": "latest_version", "value": "19.0.0"})
    )
    assert rel_calls[0].route_id == "github:get:/repos/{owner}/{repo}/releases/latest"
    assert rel_calls[0].path_params == {"owner": "facebook", "repo": "react"}

    repo_calls = package.plan(
        _claim({"repo": "facebook/react", "field": "license", "value": "MIT"})
    )
    assert repo_calls[0].route_id == "github:get:/repos/{owner}/{repo}"


def test_plan_missing_facts_returns_empty() -> None:
    assert package.plan(_claim({"name": "lodash", "field": "vulnerable", "value": "false"})) == []
    assert package.plan(_claim({"field": "stars", "value": "100"})) == []


def test_read_osv_vulnerable_contradicted_and_supported() -> None:
    _, result = _load_sample("package_osv_lodash_4_17_15.json")

    ev_safe = package.read(
        _claim(
            {
                "name": "lodash",
                "ecosystem": "npm",
                "version": "4.17.15",
                "field": "vulnerable",
                "value": "false",
            }
        ),
        [result],
    )
    assert ev_safe[0].stance == "contradicts"
    assert ev_safe[0].quote == "Regular Expression Denial of Service (ReDoS) in lodash"
    assert ev_safe[0].url == "https://osv.dev/vulnerability/GHSA-29mw-wpgm-hmr9"

    ev_vuln = package.read(
        _claim(
            {
                "name": "lodash",
                "ecosystem": "npm",
                "version": "4.17.15",
                "field": "vulnerable",
                "value": "true",
            }
        ),
        [result],
    )
    assert ev_vuln[0].stance == "supports"


def test_read_osv_clean_empty_body_explains_not_proven_safe() -> None:
    _, result = _load_sample("package_osv_lodash_clean.json")
    _, registry = _load_sample("package_registry_left_pad.json")
    ev = package.read(
        _claim(
            {
                "name": "left-pad",
                "ecosystem": "npm",
                "version": "1.3.0",
                "field": "vulnerable",
                "value": "false",
            }
        ),
        [result, registry],
    )
    assert ev[0].stance == "supports"
    assert "does not prove the package is safe" in ev[0].why.lower()

    ev_claimed_vuln = package.read(
        _claim(
            {
                "name": "left-pad",
                "ecosystem": "npm",
                "version": "1.3.0",
                "field": "vulnerable",
                "value": "true",
            }
        ),
        [result],
    )
    assert ev_claimed_vuln[0].stance == "unclear"
    assert "does not prove the package is safe" in ev_claimed_vuln[0].why.lower()


def test_read_github_301_moved_returns_unclear_with_warning() -> None:
    _, repo_res = _load_sample("package_github_repo_react.json")
    ev_repo = package.read(
        _claim({"repo": "facebook/react", "field": "license", "value": "MIT"}), [repo_res]
    )
    assert ev_repo[0].stance == "unclear"
    assert len(ev_repo[0].warnings) == 1
    assert "301" in ev_repo[0].warnings[0]

    _, rel_res = _load_sample("package_github_release_react.json")
    ev_rel = package.read(
        _claim({"repo": "facebook/react", "field": "latest_version", "value": "19.0.0"}), [rel_res]
    )
    assert ev_rel[0].stance == "unclear"
    assert len(ev_rel[0].warnings) == 1


def test_read_github_404_exists_and_other_fields() -> None:
    _, res = _load_sample("package_github_not_found.json")

    ev_exists = package.read(
        _claim(
            {"repo": "facebook/this-repo-does-not-exist-xyz", "field": "exists", "value": "true"}
        ),
        [res],
    )
    assert ev_exists[0].stance == "contradicts"

    ev_not_exists = package.read(
        _claim(
            {"repo": "facebook/this-repo-does-not-exist-xyz", "field": "exists", "value": "false"}
        ),
        [res],
    )
    assert ev_not_exists[0].stance == "supports"

    ev_stars = package.read(
        _claim({"repo": "facebook/this-repo-does-not-exist-xyz", "field": "stars", "value": "100"}),
        [res],
    )
    assert ev_stars[0].stance == "unclear"


def test_read_github_200_fields_supported_and_contradicted() -> None:
    repo_call = Call(
        route_id="github:get:/repos/{owner}/{repo}",
        path_params={"owner": "pallets", "repo": "flask"},
    )
    repo_res = CallResult(
        call=repo_call,
        ok=True,
        status=200,
        body={
            "full_name": "pallets/flask",
            "html_url": "https://github.com/pallets/flask",
            "stargazers_count": 68500,
            "license": {"spdx_id": "BSD-3-Clause", "name": "BSD 3-Clause License"},
        },
    )
    assert (
        package.read(
            _claim({"repo": "pallets/flask", "field": "exists", "value": "true"}), [repo_res]
        )[0].stance
        == "supports"
    )
    assert (
        package.read(
            _claim({"repo": "pallets/flask", "field": "license", "value": "BSD-3-Clause"}),
            [repo_res],
        )[0].stance
        == "supports"
    )
    assert (
        package.read(
            _claim({"repo": "pallets/flask", "field": "license", "value": "MIT"}), [repo_res]
        )[0].stance
        == "contradicts"
    )
    assert (
        package.read(
            _claim({"repo": "pallets/flask", "field": "stars", "value": "68,000"}), [repo_res]
        )[0].stance
        == "supports"
    )
    assert (
        package.read(
            _claim({"repo": "pallets/flask", "field": "stars", "value": "10,000"}), [repo_res]
        )[0].stance
        == "contradicts"
    )

    rel_call = Call(
        route_id="github:get:/repos/{owner}/{repo}/releases/latest",
        path_params={"owner": "pallets", "repo": "flask"},
    )
    rel_res = CallResult(
        call=rel_call,
        ok=True,
        status=200,
        body={
            "tag_name": "v3.1.0",
            "html_url": "https://github.com/pallets/flask/releases/tag/v3.1.0",
            "published_at": "2024-11-13T12:00:00Z",
        },
    )
    ev_ver = package.read(
        _claim({"repo": "pallets/flask", "field": "latest_version", "value": "3.1.0"}), [rel_res]
    )
    assert ev_ver[0].stance == "supports"
    assert ev_ver[0].quote == "tag_name: v3.1.0"
    assert ev_ver[0].source_date == "2024-11-13"

    ev_wrong_ver = package.read(
        _claim({"repo": "pallets/flask", "field": "latest_version", "value": "2.0.0"}), [rel_res]
    )
    assert ev_wrong_ver[0].stance == "contradicts"


def test_read_429_missing_facts_and_empty_return_unclear() -> None:
    call = Call(route_id="osv:post:/v1/query", body={"package": {"name": "x", "ecosystem": "npm"}})
    claim = _claim({"name": "x", "ecosystem": "npm", "field": "vulnerable", "value": "false"})

    assert (
        package.read(claim, [CallResult(call=call, ok=False, status=429, body={})])[0].stance
        == "unclear"
    )
    assert (
        package.read(_claim({"name": "x"}), [CallResult(call=call, ok=True, status=200, body={})])[
            0
        ].stance
        == "unclear"
    )
    assert (
        package.read(claim, [CallResult(call=call, ok=True, status=200, body=None)])[0].stance
        == "unclear"
    )

    gh_call = Call(
        route_id="github:get:/repos/{owner}/{repo}", path_params={"owner": "a", "repo": "b"}
    )
    gh_claim = _claim({"repo": "a/b", "field": "stars", "value": "10"})
    assert (
        package.read(gh_claim, [CallResult(call=gh_call, ok=False, status=429, body={})])[0].stance
        == "unclear"
    )
    assert (
        package.read(gh_claim, [CallResult(call=gh_call, ok=True, status=200, body={})])[0].stance
        == "unclear"
    )


def test_read_osv_zero_day_guarantee_is_unclear() -> None:
    _, result = _load_sample("package_osv_lodash_clean.json")
    _, registry = _load_sample("package_registry_left_pad.json")
    claim = Claim(
        id="c1",
        text="The package left-pad 1.3.0 is guaranteed to be 100% free of any undiscovered zero-day bugs.",
        start=0,
        end=89,
        kind="package",
        facts={
            "name": "left-pad",
            "ecosystem": "npm",
            "version": "1.3.0",
            "field": "vulnerable",
            "value": "false",
        },
    )
    assert package.read(claim, [result, registry])[0].stance == "unclear"


def test_read_github_404_positive_exists_with_negated_slug() -> None:
    call = Call(
        route_id="github:get:/repos/{owner}/{repo}",
        path_params={"owner": "facebook", "repo": "this-repo-does-not-exist-xyz"},
    )
    res = CallResult(call=call, ok=False, status=404, body={"message": "Not Found"})
    claim = Claim(
        id="c1",
        text="The GitHub repository facebook/this-repo-does-not-exist-xyz exists.",
        start=0,
        end=67,
        kind="package",
        facts={
            "repo": "facebook/this-repo-does-not-exist-xyz",
            "field": "exists",
            "value": "false",
        },
    )
    assert package.read(claim, [res])[0].stance == "contradicts"

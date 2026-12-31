"""Tests for Row 3 extras: Exa fallback toggle, URL checking via Firecrawl, and MCP server."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from receipts.api import create_app
from receipts.contracts import Call, CallResult, CheckResult, Claim, Event, Verdict
from receipts.engine.web import EXA, FIRECRAWL, TAVILY, search
from receipts.mcp_server import check_claims, run_check


def test_search_disable_exa_falls_back_directly_to_tavily() -> None:
    seen: list[tuple[str, str | None]] = []

    async def fake_call(call: Call, fallback_for: str | None) -> CallResult:
        seen.append((call.route_id, fallback_for))
        return CallResult(
            call=call,
            ok=True,
            status=200,
            body={
                "results": [
                    {
                        "url": "https://example.com/article",
                        "title": "Example",
                        "content": "Node 22 is an active LTS release.",
                    }
                ]
            },
        )

    pages = asyncio.run(search("Node 22 LTS", fake_call, disable_exa=True))
    assert seen == [(TAVILY, EXA)]
    assert len(pages) == 1
    assert pages[0].url == "https://example.com/article"


class _StubProduck:
    def __init__(self, markdown: str) -> None:
        self.markdown = markdown
        self.calls: list[Call] = []

    async def call(self, call: Call) -> CallResult:
        self.calls.append(call)
        return CallResult(
            call=call,
            ok=True,
            status=200,
            body={"data": {"markdown": self.markdown, "metadata": {"statusCode": 200}}},
        )


class _StubChecker:
    def __init__(self, markdown: str = "") -> None:
        self._produck = _StubProduck(markdown)
        self.last_disable_exa: bool | None = None
        self.last_text: str | None = None

    async def run(self, check: CheckResult, emit, *, disable_exa: bool = False) -> None:
        self.last_disable_exa = disable_exa
        self.last_text = check.text
        claim = Claim(id="c1", text=check.text, start=0, end=len(check.text), kind="general")
        verdict = Verdict(claim_id="c1", label="supported", reason="Verified in test.")
        check.claims = [claim]
        check.verdicts = [verdict]
        check.status = "done"
        await emit(Event(type="done"))


def test_api_accepts_url_and_disable_exa_flag() -> None:
    checker = _StubChecker(markdown="Bengaluru is the capital of Karnataka.")
    app = create_app(checker=checker)  # type: ignore[arg-type]
    with TestClient(app) as client:
        resp = client.post(
            "/api/checks",
            json={"url": "https://example.com/post", "disable_exa": True},
        )
        assert resp.status_code == 202
        check_id = resp.json()["id"]
        got = client.get(f"/api/checks/{check_id}")
        assert got.status_code == 200
        assert got.json()["text"] == "Bengaluru is the capital of Karnataka."
        assert checker.last_disable_exa is True
        assert checker._produck.calls[0].route_id == FIRECRAWL


def test_mcp_server_run_check_and_tool_registered() -> None:
    checker = _StubChecker()
    result = asyncio.run(
        run_check("Python was created by Guido van Rossum.", disable_exa=True, checker=checker)  # type: ignore[arg-type]
    )
    assert result["status"] == "done"
    assert result["verdicts"][0]["label"] == "supported"
    assert checker.last_disable_exa is True
    assert callable(check_claims)

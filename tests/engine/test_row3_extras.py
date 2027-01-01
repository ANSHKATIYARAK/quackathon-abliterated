"""Tests for Row 3 extras: Exa fallback toggle, URL checking via Firecrawl, and MCP server."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from receipts.api import ALL_PER_HOUR, PER_HOUR, create_app
from receipts.contracts import Call, CallResult, CheckResult, Claim, Event, Verdict
from receipts.engine.checker import Checker
from receipts.engine.web import (
    EXA,
    FIRECRAWL,
    TAVILY,
    cut_off_markdown,
    plain_links,
    search,
)
from receipts.mcp_server import check_claims, run_check


def test_exa_switched_off_is_not_reported_as_a_failure() -> None:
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
    assert seen == [(TAVILY, None)]
    assert len(pages) == 1
    assert pages[0].url == "https://example.com/article"


def test_exa_failure_is_reported_as_a_fallback() -> None:
    seen: list[tuple[str, str | None]] = []

    async def fake_call(call: Call, fallback_for: str | None) -> CallResult:
        seen.append((call.route_id, fallback_for))
        return CallResult(call=call, ok=False, status=503)

    assert asyncio.run(search("Node 22 LTS", fake_call)) == []
    assert seen == [(EXA, None), (TAVILY, EXA)]


class _StubProduck:
    """Answers page reads. Everything else fails."""

    def __init__(self, markdown: str) -> None:
        self.markdown = markdown
        self.calls: list[Call] = []

    async def call(self, call: Call) -> CallResult:
        self.calls.append(call)
        body = {"data": {"markdown": self.markdown, "metadata": {"statusCode": 200}}}
        return CallResult(call=call, ok=True, status=200, body=body)


class _NoClaimsLLM:
    async def ask(self, _system: str, _text: str, shape):
        return shape(claims=[])


class _StubChecker:
    def __init__(self) -> None:
        self.runs: list[dict] = []

    async def run(self, check: CheckResult, emit, *, url=None, disable_exa: bool = False) -> None:
        self.runs.append({"text": check.text, "url": url, "disable_exa": disable_exa})
        claim = Claim(id="c1", text=check.text, start=0, end=len(check.text), kind="general")
        verdict = Verdict(claim_id="c1", label="supported", reason="Verified in test.")
        check.claims = [claim]
        check.verdicts = [verdict]
        check.status = "done"
        await emit(Event(type="done"))


def _read(markdown: str) -> tuple[CheckResult, list[Event], _StubProduck]:
    produck, events = _StubProduck(markdown), []
    check = CheckResult(id="x", text="", status="running")

    async def emit(event: Event) -> None:
        events.append(event)

    checker = Checker(produck, _NoClaimsLLM())  # type: ignore[arg-type]
    asyncio.run(checker.run(check, emit, url="https://example.com/post"))
    return check, events, produck


def test_a_link_is_read_with_firecrawl() -> None:
    check, events, produck = _read("Bengaluru is the capital of <!-- hidden -->Karnataka.")
    assert check.status == "done"
    assert check.text == "Bengaluru is the capital of Karnataka."
    assert events[0].data["text"] == check.text
    assert [c.route_id for c in produck.calls] == [FIRECRAWL]


def test_a_long_page_is_cut_between_words() -> None:
    check, _, _ = _read("word " * 5000)
    assert 9_990 < len(check.text) <= 10_000
    assert check.text.endswith("word")


@pytest.mark.parametrize("end", ["", "\\", "\\u00", "\\ud83d"])
def test_a_page_cut_off_by_produck_keeps_the_text_we_got(end: str) -> None:
    body = '{"data":{"markdown":"Say \\"hi\\".\\nBengaluru is a city' + end
    assert cut_off_markdown(body) == 'Say "hi".\nBengaluru is a city'
    assert cut_off_markdown('{"data":{"metad') is None


def test_links_become_plain_words() -> None:
    text = (
        '![logo](https://a.b/c.png)The [Palace](https://a.b/P_(x) "Palace") is [old](https://a.b).'
    )
    assert plain_links(text) == "The Palace is old."
    menu = "- [Home](/)\n- [About](/about)\n\nOpened in [1887](/1887)."
    assert plain_links(menu).strip() == "Opened in 1887."


def test_an_unreadable_page_fails_with_a_message() -> None:
    check, events, _ = _read("")
    assert check.status == "failed"
    assert events[-1].type == "error"
    assert "couldn't read that page" in events[-1].data["message"]


@pytest.mark.parametrize("field", ["url", "text"])
def test_api_accepts_a_link(field: str) -> None:
    checker = _StubChecker()
    with TestClient(create_app(checker=checker)) as client:  # type: ignore[arg-type]
        link = "https://example.com/post"
        resp = client.post("/api/checks", json={field: link, "disable_exa": True})
        assert resp.status_code == 202
        assert client.get(f"/api/checks/{resp.json()['id']}").json()["status"] == "done"
    assert checker.runs == [{"text": "", "url": link, "disable_exa": True}]


@pytest.mark.parametrize(
    "link",
    [
        "ftp://example.com/a",
        "http://localhost:8000/",
        "http://127.0.0.1/x",
        "http://169.254.169.254/latest",
        "http://10.0.0.5/",
        "http://[::1]/",
        "http://[bad/",
        "https://user:secret@example.com/",
    ],
)
def test_private_or_broken_links_are_refused(link: str) -> None:
    checker = _StubChecker()
    with TestClient(create_app(checker=checker)) as client:  # type: ignore[arg-type]
        assert client.post("/api/checks", json={"url": link}).status_code == 422
    assert checker.runs == []


def test_text_with_a_link_in_it_is_still_text() -> None:
    checker = _StubChecker()
    with TestClient(create_app(checker=checker)) as client:  # type: ignore[arg-type]
        text = "https://example.com says Python came out in 1991."
        assert client.post("/api/checks", json={"text": text}).status_code == 202
        assert client.post("/api/checks", json={}).status_code == 422
    assert [(r["text"], r["url"]) for r in checker.runs] == [(text, None)]


def test_links_over_the_hourly_limit_cost_nothing() -> None:
    checker = _StubChecker()
    with TestClient(create_app(checker=checker)) as client:  # type: ignore[arg-type]
        body = {"url": "https://example.com/post"}
        codes = [client.post("/api/checks", json=body).status_code for _ in range(PER_HOUR + 5)]
    assert codes == [202] * PER_HOUR + [429] * 5
    assert len(checker.runs) == PER_HOUR


def test_faked_addresses_cannot_pass_the_shared_limit() -> None:
    checker = _StubChecker()
    # Render's proxy adds the header; uvicorn then uses it as the visitor's address.
    app = ProxyHeadersMiddleware(create_app(checker=checker), trusted_hosts="*")  # type: ignore[arg-type]
    with TestClient(app) as client:
        for n in range(ALL_PER_HOUR):
            headers = {"X-Forwarded-For": f"203.0.113.{n}"}
            assert client.post("/api/checks", json={"text": "Hi"}, headers=headers).is_success
        for address in ("198.51.100.1", "127.0.0.1"):
            headers = {"X-Forwarded-For": address}
            resp = client.post("/api/checks", json={"text": "Hi"}, headers=headers)
            assert resp.status_code == 429
    assert len(checker.runs) == ALL_PER_HOUR


def test_mcp_server_run_check_and_tool_registered() -> None:
    checker = _StubChecker()
    result = asyncio.run(
        run_check("Python was created by Guido van Rossum.", disable_exa=True, checker=checker)  # type: ignore[arg-type]
    )
    assert result["status"] == "done"
    assert result["verdicts"][0]["label"] == "supported"
    assert checker.runs[0]["disable_exa"] is True
    assert callable(check_claims)


def test_mcp_server_checks_public_links_only() -> None:
    checker = _StubChecker()
    good = asyncio.run(run_check(url="https://example.com/post", checker=checker))  # type: ignore[arg-type]
    assert good["status"] == "done" and checker.runs[0]["url"] == "https://example.com/post"
    for link in ("http://127.0.0.1/", "http://169.254.169.254/latest", "file:///etc/passwd"):
        bad = asyncio.run(run_check(url=link, checker=checker))  # type: ignore[arg-type]
        assert bad["status"] == "failed" and "can't be checked" in bad["error"]
    assert len(checker.runs) == 1

"""Expose Receipts as a stdio MCP server so AI agents can fact-check claims directly.

Run:
    uv run python -m receipts.mcp_server
"""

from __future__ import annotations

import secrets
from typing import Any

from mcp.server.mcpserver import MCPServer

from receipts.api import is_public_link
from receipts.contracts import CheckResult, Event
from receipts.engine import settings
from receipts.engine.checker import Checker
from receipts.engine.llm import LLM
from receipts.engine.produck import Produck
from receipts.engine.safety import clean

mcp = MCPServer("receipts")


async def _noop_emit(_: Event) -> None:
    return None


async def run_check(
    text: str = "",
    *,
    url: str | None = None,
    disable_exa: bool = False,
    checker: Checker | None = None,
) -> dict[str, Any]:
    """Check the claims in `text`, or on the page at `url`, and return a CheckResult dictionary."""
    url = (url or "").strip() or None
    cleaned = "" if url else clean(text).strip()[:10_000]
    if url and not is_public_link(url):
        return CheckResult(
            id="bad-link",
            text="",
            status="failed",
            error="That link can't be checked. Use a public http or https page.",
        ).model_dump()
    if not url and not cleaned:
        return CheckResult(
            id="empty",
            text="",
            status="failed",
            error="There is no text to check.",
        ).model_dump()

    owns_clients = checker is None
    produck: Produck | None = None
    llm: LLM | None = None
    if checker is None:
        config = settings.load()
        if config.missing:
            missing = ", ".join(config.missing)
            return CheckResult(
                id="unconfigured",
                text=cleaned,
                status="failed",
                error=f"Receipts is not configured. Missing: {missing}",
            ).model_dump()
        produck = Produck(config.produck_key)
        llm = LLM(config.llm_url, config.llm_key, config.llm_model)
        checker = Checker(produck, llm)

    result = CheckResult(id=secrets.token_urlsafe(9), text=cleaned, status="running")
    try:
        await checker.run(result, _noop_emit, url=url, disable_exa=disable_exa)
    finally:
        if owns_clients:
            if produck is not None:
                await produck.close()
            if llm is not None:
                await llm.close()
    return result.model_dump()


@mcp.tool()
async def check_claims(
    text: str = "", url: str | None = None, disable_exa: bool = False
) -> dict[str, Any]:
    """Split an AI answer into factual claims, verify them via Produck MCP, and return verbatim proof.

    Give the answer as `text`, or give the `url` of a public page to check instead."""
    return await run_check(text, url=url, disable_exa=disable_exa)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

"""Client for Produck's hosted MCP router. Every outside API call goes through here."""

import asyncio
import json
import time
from collections import OrderedDict
from typing import Any

import httpx

from receipts.contracts import Call, CallResult

MCP_URL = "https://agentic.tryproduck.com/mcp"
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
MAX_WAIT = 8.0
# Lookups answer in 1 to 3 seconds, so a longer wait means the call is stuck. Pages are slower.
CALL_SECONDS = 12
PAGE_SECONDS = 25
CACHE_SECONDS = 600
CACHE_SIZE = 500

CALL_JS = """async () => {
  try { return { response: await produck.call(%s) }; }
  catch (e) { return { thrown: String((e && e.message) || e) }; }
}"""
SEARCH_JS = """async () => produck.search(%s, %s)"""


class ProduckError(Exception):
    """Produck itself failed, as opposed to one of the APIs behind it."""

    def __init__(self, message: str, attempts: int = 1, status: int | None = None):
        super().__init__(message)
        self.attempts = attempts
        self.status = status


class Produck:
    def __init__(
        self,
        key: str,
        transport: httpx.AsyncBaseTransport | None = None,
        tries: int = 3,
        backoff: float = 0.7,
    ):
        self._http = httpx.AsyncClient(
            headers={
                "Authorization": f"Bearer {key}",
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2025-06-18",
            },
            timeout=httpx.Timeout(PAGE_SECONDS, connect=8),
            transport=transport,
        )
        self._tries = tries
        self._backoff = backoff
        self._limit = asyncio.Semaphore(6)
        self._cache: OrderedDict[str, tuple[float, CallResult]] = OrderedDict()

    async def close(self) -> None:
        await self._http.aclose()

    async def call(self, call: Call) -> CallResult:
        """Call one route. Never raises: a failure comes back as ok=False."""
        key = call.model_dump_json()
        cached = self._cache.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1].model_copy(update={"latency_ms": 0}, deep=True)

        started = time.monotonic()
        result = await self._call_with_retries(call)
        result.latency_ms = round((time.monotonic() - started) * 1000)
        if result.ok or result.status == 404:
            self._cache[key] = (time.monotonic(), result.model_copy(deep=True))
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return result

    async def _call_with_retries(self, call: Call) -> CallResult:
        args = {k: v for k, v in call.model_dump().items() if v not in (None, {})}
        code = CALL_JS % json.dumps(args)
        seconds = PAGE_SECONDS if call.route_id.startswith("firecrawl:") else CALL_SECONDS
        result = CallResult(call=call, ok=False, error="Not tried")
        for attempt in range(1, self._tries + 1):
            try:
                answer = await self._tool_once("execute", code, seconds)
            except ProduckError as error:
                result = CallResult(
                    call=call, ok=False, status=error.status, error=str(error), attempts=attempt
                )
                if error.status in (400, 401, 403):
                    return result
                await self._wait(attempt)
                continue
            result, wait = read_answer(call, answer)
            result.attempts = attempt
            if result.ok or result.status not in RETRY_STATUS:
                return result
            await self._wait(attempt, wait)
        return result

    async def search(self, query: str, provider: str | None = None, limit: int = 5) -> list[dict]:
        """Find services, or routes inside one service, with Produck's search tool."""
        options = {"limit": limit} | ({"provider": provider} if provider else {})
        code = SEARCH_JS % (json.dumps(query), json.dumps(options))
        for attempt in range(1, self._tries + 1):
            try:
                answer = await self._tool_once("search", code, CALL_SECONDS)
                if not isinstance(answer, dict):
                    raise ProduckError("Search returned nothing")
                return answer.get("candidates") or answer.get("providers") or []
            except ProduckError as error:
                error.attempts = attempt
                if attempt == self._tries:
                    raise
                await self._wait(attempt)
        return []

    async def _wait(self, attempt: int, seconds: float | None = None) -> None:
        if attempt < self._tries:
            await asyncio.sleep(min(seconds or self._backoff * 2 ** (attempt - 1), MAX_WAIT))

    async def _tool_once(self, tool: str, code: str, seconds: float = PAGE_SECONDS) -> Any:
        request = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool, "arguments": {"code": code}},
        }
        try:
            async with self._limit:
                response = await self._http.post(
                    MCP_URL, json=request, timeout=httpx.Timeout(seconds, connect=8)
                )
        except httpx.TimeoutException as error:
            raise ProduckError("Produck took too long to answer") from error
        except httpx.HTTPError as error:
            raise ProduckError("Could not reach Produck") from error
        if response.status_code == 401:
            # Produck also answers 401 when a route needs an account that isn't connected.
            message = "Produck refused: check the API key, or connect this service's account"
            raise ProduckError(message, status=401)
        if response.status_code != 200:
            message = f"Produck is not available ({response.status_code})"
            raise ProduckError(message, status=response.status_code)
        try:
            message = parse_message(response.text)
            payload = json.loads(message["result"]["content"][0]["text"])
        except (ValueError, KeyError, IndexError, TypeError) as error:
            raise ProduckError("Produck sent an answer we could not read") from error
        if payload.get("error"):
            raise ProduckError(f"Produck: {str(payload['error'])[:200]}")
        return payload.get("result")


def parse_message(text: str) -> dict:
    """MCP servers may answer with plain JSON or with an event stream."""
    if text.lstrip().startswith("{"):
        return json.loads(text)
    lines = [line[5:] for line in text.splitlines() if line.startswith("data:")]
    return json.loads(lines[-1])


def read_answer(call: Call, answer: Any) -> tuple[CallResult, float | None]:
    if not isinstance(answer, dict) or not isinstance(answer.get("response"), dict):
        thrown = answer.get("thrown") if isinstance(answer, dict) else None
        return CallResult(call=call, ok=False, error=str(thrown or "Empty answer")[:300]), None
    response = answer["response"]
    status = response.get("status")
    if status is None:
        error = str(response.get("error") or "Empty answer")[:300]
        return CallResult(call=call, ok=False, error=error), None
    ok = isinstance(status, int) and 200 <= status < 300
    wait = None
    try:
        wait = float((response.get("headers") or {}).get("retry-after"))
    except (TypeError, ValueError):
        pass
    error = None if ok else f"The service answered with status {status}"
    body = response.get("body")
    if isinstance(body, str) and body[:1] in "{[":
        try:
            body = json.loads(body)
        except ValueError:
            pass
    result = CallResult(call=call, ok=ok, status=status, body=body, error=error)
    return result, wait

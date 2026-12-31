import asyncio
import json

import httpx

from receipts.contracts import Call
from receipts.engine.produck import Produck

CALL = Call(route_id="x:get:/y", query={"q": 'tricky "quotes" \u2028 </script>'})


def tool(result, error=None):
    text = json.dumps({"result": result, "error": error, "logs": []})
    body = {"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": text}]}}
    return httpx.Response(200, json=body)


def answer(status, body=None, **headers):
    return tool({"response": {"status": status, "headers": headers, "body": body}})


def client(*replies):
    """Replies are used in order. The last one repeats."""
    seen = []

    def handle(request):
        seen.append(json.loads(request.content))
        reply = replies[min(len(seen), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return reply

    return Produck("key", transport=httpx.MockTransport(handle), backoff=0.001), seen


def test_success_is_cached():
    produck, seen = client(answer(200, {"a": 1}))

    async def go():
        return await produck.call(CALL), await produck.call(CALL)

    first, second = asyncio.run(go())
    assert first.ok and first.body == second.body == {"a": 1}
    assert len(seen) == 1
    assert "\u2028" not in seen[0]["params"]["arguments"]["code"]


def test_outage_then_recovery():
    """Seen for real on Dec 31: Produck answered 504 with an HTML page, then came back."""
    produck, seen = client(
        httpx.Response(504, text="<html>"), httpx.ReadTimeout("slow"), answer(200, [])
    )
    result = asyncio.run(produck.call(CALL))
    assert result.ok and result.attempts == 3 and len(seen) == 3


def test_full_outage_fails_cleanly_and_is_not_cached():
    produck, seen = client(httpx.Response(504, text="<html>"))
    result = asyncio.run(produck.call(CALL))
    assert not result.ok and result.status == 504 and result.attempts == 3
    asyncio.run(produck.call(CALL))
    assert len(seen) == 6


def test_rate_limit_is_retried_but_not_found_is_not():
    produck, seen = client(answer(429, **{"retry-after": "0.001"}), answer(200, {}))
    assert asyncio.run(produck.call(CALL)).attempts == 2
    produck, seen = client(answer(404, {"message": "Not Found"}))
    result = asyncio.run(produck.call(CALL))
    assert (result.ok, result.status, len(seen)) == (False, 404, 1)


def test_refused_unknown_and_thrown():
    produck, seen = client(httpx.Response(401, json={}))
    assert asyncio.run(produck.call(CALL)).status == 401 and len(seen) == 1
    produck, _ = client(tool({"response": {"error": "route_not_found"}}))
    assert asyncio.run(produck.call(CALL)).error == "route_not_found"
    produck, _ = client(tool({"thrown": "bad input"}))
    assert asyncio.run(produck.call(CALL)).error == "bad input"


def test_event_stream_and_text_body():
    data = answer(200, '{"n": 5}').text
    produck, _ = client(httpx.Response(200, text=f"event: message\ndata: {data}\n\n"))
    assert asyncio.run(produck.call(CALL)).body == {"n": 5}


def test_search_reads_services_and_routes():
    produck, seen = client(tool({"mode": "providers", "providers": [{"id": "osv"}]}))
    assert asyncio.run(produck.search("bugs")) == [{"id": "osv"}]
    assert seen[0]["params"]["name"] == "search"

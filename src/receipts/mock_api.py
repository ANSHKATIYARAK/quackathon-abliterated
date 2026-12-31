"""Fake API with example data, so the web page can be built before the engine works.

Run: uv run python -m uvicorn receipts.mock_api:app --port 8000 --reload
"""

import asyncio
import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from receipts.contracts import CheckResult, Event

EXAMPLE = Path(__file__).parents[2] / "samples" / "ui" / "check_example.json"
app = FastAPI(title="Receipts mock API")


class NewCheck(BaseModel):
    text: str = Field(min_length=1, max_length=10_000)


def example() -> CheckResult:
    return CheckResult.model_validate_json(EXAMPLE.read_text(encoding="utf-8"))


def find(check_id: str) -> CheckResult:
    result = example()
    if check_id != result.id:
        raise HTTPException(404, "No such check")
    return result


@app.post("/api/checks", status_code=202)
def start(_: NewCheck) -> dict[str, str]:
    return {"id": example().id}


@app.get("/api/checks/{check_id}")
def get(check_id: str) -> CheckResult:
    return find(check_id)


@app.get("/api/checks/{check_id}/events")
def events(check_id: str) -> StreamingResponse:
    result = find(check_id)

    async def stream():
        def line(event: Event) -> str:
            return f"event: {event.type}\ndata: {json.dumps(event.data)}\n\n"

        claims = [c.model_dump() for c in result.claims]
        yield line(Event(type="claims", data={"text": result.text, "claims": claims}))
        for verdict in result.verdicts:
            for call in verdict.calls:
                await asyncio.sleep(0.5)
                data = {"claim_id": verdict.claim_id, "call": call.model_dump()}
                yield line(Event(type="call", data=data))
            yield line(Event(type="verdict", data={"verdict": verdict.model_dump()}))
        yield line(Event(type="done"))

    return StreamingResponse(stream(), media_type="text/event-stream")

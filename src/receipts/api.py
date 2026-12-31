"""The real API. Same addresses as the mock.

Run: uv run python -m uvicorn receipts.api:app --port 8000
"""

import asyncio
import json
import secrets
import time
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from receipts.contracts import Call, CheckResult, Event
from receipts.engine import settings
from receipts.engine.checker import Checker
from receipts.engine.llm import LLM
from receipts.engine.produck import Produck
from receipts.engine.safety import clean, clean_page
from receipts.engine.web import Page, read_page

MAX_RUNNING = 5
MAX_KEPT = 300
PER_HOUR = 30
WEB = Path(__file__).parents[2] / "web" / "dist"


class NewCheck(BaseModel):
    text: str = Field(default="", max_length=10_000)
    url: str | None = Field(default=None, max_length=2_048)
    disable_exa: bool = False


def _extract_url(new: NewCheck) -> str | None:
    candidate = (new.url or "").strip()
    if not candidate:
        raw = new.text.strip()
        if raw.startswith(("http://", "https://")) and not any(ch.isspace() for ch in raw):
            candidate = raw
    if candidate.startswith(("http://", "https://")):
        return candidate
    return None


class Job:
    """One check, plus every event so far, so a page that joins late misses nothing."""

    def __init__(self, check: CheckResult):
        self.check = check
        self.events: list[Event] = []
        self._changed = asyncio.Condition()

    async def emit(self, event: Event) -> None:
        async with self._changed:
            self.events.append(event)
            self._changed.notify_all()

    async def follow(self):
        sent = 0
        while True:
            async with self._changed:
                try:
                    async with asyncio.timeout(15):
                        while len(self.events) == sent:
                            await self._changed.wait()
                except TimeoutError:
                    pass
                new = self.events[sent:]
            sent += len(new)
            if not new:
                yield ": still working\n\n"
            for event in new:
                yield f"event: {event.type}\ndata: {json.dumps(event.data)}\n\n"
                if event.type in ("done", "error"):
                    return


def create_app(checker: Checker | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config = settings.load()
        app.state.checker, app.state.missing = checker, []
        clients = []
        if checker is None:
            app.state.missing = config.missing
            if not config.missing:
                produck = Produck(config.produck_key)
                llm = LLM(config.llm_url, config.llm_key, config.llm_model)
                clients = [produck, llm]
                app.state.checker = Checker(produck, llm)
        yield
        for task in list(tasks):
            task.cancel()
        for client in clients:
            await client.close()

    app = FastAPI(title="Receipts", lifespan=lifespan)
    jobs: OrderedDict[str, Job] = OrderedDict()
    tasks: set[asyncio.Task] = set()
    visits: defaultdict[str, deque[float]] = defaultdict(deque)

    def find(check_id: str) -> Job:
        if check_id not in jobs:
            raise HTTPException(404, "No such check")
        return jobs[check_id]

    @app.get("/api/health")
    def health(request: Request) -> dict:
        missing = request.app.state.missing
        return {"ready": not missing, "missing": missing}

    @app.post("/api/checks", status_code=202)
    async def start(new: NewCheck, request: Request) -> dict[str, str]:
        runner = request.app.state.checker
        if runner is None:
            missing = ", ".join(request.app.state.missing)
            raise HTTPException(503, f"The server isn't set up yet. Missing: {missing}")
        target_url = _extract_url(new)
        if target_url:

            async def _fetch(call: Call, _: str | None):
                return await runner._produck.call(call)

            fetched = await read_page(Page(url=target_url, text=""), _fetch)
            if fetched is None or not fetched.text.strip():
                raise HTTPException(422, f"Could not read text from {target_url}")
            text = clean_page(fetched.text).strip()[:10_000]
        else:
            text = clean(new.text).strip()
        if not text:
            raise HTTPException(422, "There is no text to check")
        if len(tasks) >= MAX_RUNNING:
            raise HTTPException(429, "We're busy right now. Try again in a minute.")
        visitor = request.client.host if request.client else "?"
        now, recent = time.monotonic(), visits[visitor]
        while recent and now - recent[0] > 3600:
            recent.popleft()
        if len(recent) >= PER_HOUR and visitor != "127.0.0.1":  # the benchmark runs locally
            raise HTTPException(429, "You've reached the limit for this hour.")
        recent.append(now)

        job = Job(CheckResult(id=secrets.token_urlsafe(9), text=text, status="running"))
        jobs[job.check.id] = job
        while len(jobs) > MAX_KEPT:
            jobs.popitem(last=False)
        task = asyncio.create_task(runner.run(job.check, job.emit, disable_exa=new.disable_exa))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        return {"id": job.check.id}

    @app.get("/api/checks/{check_id}")
    def get(check_id: str) -> CheckResult:
        return find(check_id).check

    @app.get("/api/checks/{check_id}/events")
    def events(check_id: str) -> StreamingResponse:
        headers = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        stream = find(check_id).follow()
        return StreamingResponse(stream, media_type="text/event-stream", headers=headers)

    if WEB.exists():

        @app.get("/c/{check_id}", include_in_schema=False)
        def shared_page(check_id: str) -> FileResponse:
            return FileResponse(WEB / "index.html")

        app.mount("/", StaticFiles(directory=WEB, html=True))
    return app


app = create_app()

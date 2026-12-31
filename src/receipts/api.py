"""The real API. Same addresses as the mock.

Run: uv run python -m uvicorn receipts.api:app --port 8000
"""

import asyncio
import ipaddress
import json
import re
import secrets
import time
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from receipts.contracts import CheckResult, Event
from receipts.engine import settings
from receipts.engine.checker import Checker
from receipts.engine.llm import LLM
from receipts.engine.produck import Produck
from receipts.engine.safety import clean

MAX_RUNNING = 5
MAX_KEPT = 300
PER_HOUR = 30  # per visitor
ALL_PER_HOUR = 200  # everyone together, so nobody can use up our Produck credits
WEB = Path(__file__).parents[2] / "web" / "dist"


class NewCheck(BaseModel):
    text: str = Field(default="", max_length=10_000)
    url: str | None = Field(default=None, max_length=2_048)
    disable_exa: bool = False


def page_url(new: NewCheck) -> str | None:
    """The page to read, if they sent a link instead of text."""
    link = (new.url or "").strip()
    if not link:
        text = new.text.strip()
        if not re.fullmatch(r"https?://\S+", text):
            return None
        link = text
    if not is_public_link(link):
        raise HTTPException(422, "That link can't be checked. Use a public http or https page.")
    return link


def is_public_link(link: str) -> bool:
    try:
        parts = urlsplit(link)
        host = (parts.hostname or "").rstrip(".")
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or parts.username or parts.password:
        return False
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        return "." in host and not host.endswith((".local", ".localhost", ".internal"))


def is_full(times: deque[float], now: float, limit: int) -> bool:
    while times and now - times[0] > 3600:
        times.popleft()
    return len(times) >= limit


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
    everyone: deque[float] = deque()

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
        url = page_url(new)
        text = "" if url else clean(new.text).strip()
        if not url and not text:
            raise HTTPException(422, "There is no text to check")
        # Limits come before any outside call, so a refused request costs nothing.
        if len(tasks) >= MAX_RUNNING:
            raise HTTPException(429, "We're busy right now. Try again in a minute.")
        visitor = request.client.host if request.client else "?"
        # The benchmark runs locally. A forwarded request is never local, whatever it claims.
        local = visitor == "127.0.0.1" and "x-forwarded-for" not in request.headers
        if not local:
            now = time.monotonic()
            if is_full(everyone, now, ALL_PER_HOUR):
                raise HTTPException(429, "Receipts is at its limit for this hour. Try again later.")
            if is_full(visits[visitor], now, PER_HOUR):
                raise HTTPException(429, "You've reached the limit for this hour.")
            everyone.append(now)
            visits[visitor].append(now)

        job = Job(CheckResult(id=secrets.token_urlsafe(9), text=text, status="running"))
        jobs[job.check.id] = job
        while len(jobs) > MAX_KEPT:
            jobs.popitem(last=False)
        task = asyncio.create_task(
            runner.run(job.check, job.emit, url=url, disable_exa=new.disable_exa)
        )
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

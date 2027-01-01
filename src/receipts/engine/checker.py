"""Runs a whole check and reports progress as it goes."""

import asyncio
import importlib
import importlib.util
import logging
from collections.abc import Awaitable, Callable
from types import ModuleType

from receipts.contracts import (
    Call,
    CallResult,
    CallSummary,
    CheckResult,
    Claim,
    Event,
    Evidence,
    Verdict,
)
from receipts.engine.discover import discover
from receipts.engine.judge import combine, judge_passages
from receipts.engine.llm import LLM, LLMError
from receipts.engine.produck import Produck
from receipts.engine.safety import clean_page
from receipts.engine.split import split
from receipts.engine.web import Page, best_passages, plain_links, read_page, search

log = logging.getLogger("receipts")
CLAIM_SECONDS = 75
# Produck has short outages. If a source can't be reached, wait this long and ask again.
RETRY_PAUSES = (5.0, 12.0)
# Looking for an extra data service is a bonus, so it must leave time for the web search.
DISCOVER_SECONDS = 20
MAX_TEXT = 10_000
Emit = Callable[[Event], Awaitable[None]]


class Checker:
    def __init__(self, produck: Produck, llm: LLM):
        self._produck = produck
        self._llm = llm

    async def run(
        self,
        check: CheckResult,
        emit: Emit,
        *,
        url: str | None = None,
        disable_exa: bool = False,
    ) -> None:
        """Fill in `check` step by step. Always ends with a `done` or `error` event.

        With `url`, the text to check is read from that page first."""
        try:
            if url:
                check.text = await self._read(url)
                if not check.text:
                    message = "We couldn't read that page. Try pasting its text instead."
                    return await self._fail(check, emit, message)
            check.claims = await split(check.text, self._llm)
            claims = [c.model_dump() for c in check.claims]
            await emit(Event(type="claims", data={"text": check.text, "claims": claims}))
            done = await asyncio.gather(
                *(self._claim(c, check, emit, disable_exa=disable_exa) for c in check.claims)
            )
            check.verdicts = list(done)
            check.status = "done"
            await emit(Event(type="done"))
        except LLMError as error:
            await self._fail(check, emit, f"We couldn't split this text into claims. {error}.")
        except Exception:
            log.exception("Check %s failed", check.id)
            await self._fail(check, emit, "Something went wrong on our side. Please try again.")

    async def _read(self, url: str) -> str:
        async def call(call: Call, _: str | None) -> CallResult:
            return await self._produck.call(call)

        page = await read_page(Page(url=url, text=""), call)
        text = plain_links(clean_page(page.text)).strip() if page else ""
        if len(text) <= MAX_TEXT:
            return text
        return text[: text.rfind(" ", 0, MAX_TEXT) if " " in text[:MAX_TEXT] else MAX_TEXT]

    async def _fail(self, check: CheckResult, emit: Emit, message: str) -> None:
        check.status, check.error = "failed", message
        await emit(Event(type="error", data={"message": message}))

    async def _claim(
        self, claim: Claim, check: CheckResult, emit: Emit, *, disable_exa: bool = False
    ) -> Verdict:
        work = ClaimWork(claim, self._produck, self._llm, emit, disable_exa=disable_exa)
        try:
            async with asyncio.timeout(CLAIM_SECONDS):
                verdict = await work.run()
        except TimeoutError:
            verdict = work.verdict("We ran out of time before finding proof.")
        except LLMError as error:
            verdict = work.verdict(f"This wasn't fully checked. {error}.")
        except Exception:
            log.exception("Claim %s failed", claim.id)
            verdict = work.verdict("We couldn't finish checking this one.")
        check.verdicts.append(verdict)
        await emit(Event(type="verdict", data={"verdict": verdict.model_dump()}))
        return verdict


class ClaimWork:
    """Everything that happens for one claim."""

    def __init__(
        self,
        claim: Claim,
        produck: Produck,
        llm: LLM,
        emit: Emit,
        *,
        disable_exa: bool = False,
    ):
        self.claim = claim
        self.produck = produck
        self.llm = llm
        self.emit = emit
        self.disable_exa = disable_exa
        self.calls: list[CallSummary] = []
        self.official: list[Evidence] = []
        self.web: list[Evidence] = []
        self.web_done = False

    async def call(self, call: Call, fallback_for: str | None = None) -> CallResult:
        result = await self.produck.call(call)
        summary = CallSummary(
            route_id=call.route_id,
            ok=result.ok,
            status=result.status,
            attempts=result.attempts,
            latency_ms=result.latency_ms,
            fallback_for=fallback_for,
        )
        self.calls.append(summary)
        data = {"claim_id": self.claim.id, "call": summary.model_dump()}
        await self.emit(Event(type="call", data=data))
        return result

    async def run(self) -> Verdict:
        for pause in (*RETRY_PAUSES, None):
            if await self._look() or pause is None:
                break
            await asyncio.sleep(pause)
        return self.verdict()

    async def _look(self) -> bool:
        """Ask every source once. False if some could not be reached, so it's worth asking again."""
        before = len(self.calls)
        self.official = await self._ask_official_source()
        official_done = not was_down(self.calls[before:])
        if settled(self.official):
            return True
        if not self.web_done:
            before = len(self.calls)
            self.web = []
            if self.claim.kind == "general":
                self.web += await self._ask_another_service()
            if not settled(self.web):
                self.web += await self._ask_the_web()
            self.web_done = not was_down(self.calls[before:])
        return settled(self.web) or (official_done and self.web_done)

    async def _ask_official_source(self) -> list[Evidence]:
        source = load_source(self.claim.kind)
        if source is None:
            return []
        try:
            plan = source.plan(self.claim)
            results = await asyncio.gather(*(self.call(c) for c in plan))
            evidence = source.read(self.claim, list(results)) if results else []
            # A source can name other calls to try when its first one failed.
            spare = source.backup(self.claim, list(results)) if hasattr(source, "backup") else []
            if spare and not settled(evidence):
                failed = plan[0].route_id
                again = await asyncio.gather(*(self.call(c, failed) for c in spare))
                evidence = source.read(self.claim, list(again)) or evidence
            return turn_around(evidence) if self.claim.facts.get("negated") else evidence
        except Exception:
            log.exception("The %s source failed", self.claim.kind)
            return []

    async def _ask_another_service(self) -> list[Evidence]:
        try:
            async with asyncio.timeout(DISCOVER_SECONDS):
                found = await discover(self.claim, self.produck, self.llm, self.call)
        except TimeoutError:
            return []
        return await judge_passages(self.claim, found, self.llm)

    async def _ask_the_web(self) -> list[Evidence]:
        query = self.claim.facts.get("query") or self.claim.text
        pages = await search(query, self.call, disable_exa=self.disable_exa)
        passages = best_passages(self.claim.text, pages)
        evidence = await judge_passages(self.claim, passages, self.llm)
        if settled(evidence) or not pages:
            return evidence
        # The search snippets weren't enough, so read the two best pages in full.
        order = list(dict.fromkeys(p.url for p in passages)) or [p.url for p in pages]
        top = sorted(pages, key=lambda p: order.index(p.url) if p.url in order else 99)[:2]
        full = await asyncio.gather(*(read_page(page, self.call) for page in top))
        passages = best_passages(self.claim.text, [p for p in full if p], per_page=4)
        return await judge_passages(self.claim, passages, self.llm)

    def verdict(self, problem: str | None = None) -> Verdict:
        label, reason, conflict = combine(self.official, self.web)
        if label == "no_proof" and not conflict:
            if not reached(self.calls):
                reason = "We couldn't reach any source, so this wasn't checked."
            elif problem:
                reason = problem
        return Verdict(
            claim_id=self.claim.id,
            label=label,
            reason=reason,
            evidence=[*self.official, *self.web],
            conflict=conflict,
            calls=self.calls,
        )


def turn_around(evidence: list[Evidence]) -> list[Evidence]:
    """The claim denies the value that was checked, so a match proves the claim wrong."""
    other = {"supports": "contradicts", "contradicts": "supports", "unclear": "unclear"}
    return [e.model_copy(update={"stance": other[e.stance]}) for e in evidence]


def reached(calls: list[CallSummary]) -> bool:
    """Did at least one call get a real answer? "Not found" is an answer too."""
    return not calls or any(c.ok or c.status == 404 for c in calls)


def was_down(calls: list[CallSummary]) -> bool:
    """Nothing answered and at least one source was out of order, rather than refusing us."""
    busy = {None, 408, 425, 429}
    return not reached(calls) and any(c.status in busy or c.status >= 500 for c in calls)


def settled(evidence: list[Evidence]) -> bool:
    return any(e.stance != "unclear" for e in evidence)


def load_source(kind: str) -> ModuleType | None:
    """Hudaifah's file for this kind, or None until it exists."""
    name = f"receipts.sources.{kind}"
    return importlib.import_module(name) if importlib.util.find_spec(name) else None

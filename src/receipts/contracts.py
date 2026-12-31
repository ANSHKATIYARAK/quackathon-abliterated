"""Shared data shapes. Only Ansh changes this file."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Kind = Literal["company", "paper", "package", "currency", "general"]
Stance = Literal["supports", "contradicts", "unclear"]
Label = Literal["supported", "contradicted", "no_proof"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Claim(Model):
    id: str
    text: str
    # Positions in CheckResult.text, counted the way JavaScript counts: text.slice(start, end)
    start: int
    end: int
    kind: Kind
    # What the claim says, already pulled apart. Keys per kind are in docs/PLAN.md.
    facts: dict[str, str] = Field(default_factory=dict)


class Call(Model):
    """One Produck route to call. Sources return these; only the engine sends them."""

    route_id: str
    path_params: dict[str, str] = Field(default_factory=dict)
    query: dict[str, str | int] = Field(default_factory=dict)
    body: dict[str, Any] | None = None


class CallResult(Model):
    call: Call
    ok: bool
    status: int | None = None  # the provider's own status, e.g. 404
    body: Any = None
    error: str | None = None
    attempts: int = 1
    latency_ms: int = 0


class Evidence(Model):
    source: str  # "OpenAlex"
    url: str  # a page a person can open
    quote: str  # exact words or exact field from the source, never rewritten
    stance: Stance
    why: str  # one short sentence
    source_date: str | None = None
    warnings: list[str] = Field(default_factory=list)


class Verdict(Model):
    claim_id: str
    label: Label
    reason: str
    evidence: list[Evidence] = Field(default_factory=list)
    conflict: bool = False  # sources disagree
    calls: list[CallSummary] = Field(default_factory=list)


class CallSummary(Model):
    route_id: str
    ok: bool
    status: int | None = None
    attempts: int = 1
    latency_ms: int = 0
    fallback_for: str | None = None  # set when this call replaced a failed one


class CheckResult(Model):
    id: str
    text: str
    status: Literal["running", "done", "failed"]
    claims: list[Claim] = Field(default_factory=list)
    verdicts: list[Verdict] = Field(default_factory=list)
    error: str | None = None


class Event(Model):
    """One live update. `data` holds: claims -> {text, claims}, call -> {claim_id, call},
    verdict -> {verdict}, done -> {}, error -> {message}."""

    type: Literal["claims", "call", "verdict", "done", "error"]
    data: dict[str, Any] = Field(default_factory=dict)


Verdict.model_rebuild()

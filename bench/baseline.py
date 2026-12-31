"""Run testset/claims.jsonl through a plain LLM (no Produck / no tools) as a baseline.

Usage:
    uv run python -m bench.baseline --claims testset/claims.jsonl --out bench
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from bench.run import EXPECTED_LABELS, MAX_CONCURRENCY, load_claims, render_markdown, summarize
from receipts.contracts import Label
from receipts.engine import settings
from receipts.engine.llm import LLM, LLMError

SYSTEM = """You are a plain AI model without internet access or external tools.
Judge whether the single claim below is supported (true), contradicted (false), or no_proof (you
cannot tell for sure). Reply with `label` ("supported", "contradicted", or "no_proof") and a short
one-sentence `reason`."""


class BaselineAnswer(BaseModel):
    label: Label
    reason: str


async def judge_one(
    llm: LLM,
    claim: dict[str, Any],
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    async with sem:
        started = time.monotonic()
        text = str(claim["text"])
        base = {
            "text": text,
            "kind": str(claim["kind"]),
            "expected": str(claim["label"]),
            "proof": str(claim.get("proof", "")),
        }
        try:
            ans = await llm.ask(SYSTEM, f"<claim>{text}</claim>", BaselineAnswer)
            actual = ans.label if ans.label in EXPECTED_LABELS else "error"
            return {
                **base,
                "actual": actual,
                "reason": ans.reason,
                "error": None if actual != "error" else f"Unexpected label {ans.label!r}",
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }
        except LLMError as exc:
            return {
                **base,
                "actual": "error",
                "reason": "",
                "error": str(exc),
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }


def render_comparison(receipts_summary: dict[str, Any], baseline_summary: dict[str, Any]) -> str:
    """Render a side-by-side Markdown comparison of Receipts vs a plain LLM baseline."""
    r_fs = receipts_summary["false_supported"]
    b_fs = baseline_summary["false_supported"]
    lines = [
        "# Receipts vs Plain LLM Baseline",
        "",
        "| Metric | Receipts (Produck MCP) | Plain LLM (no tools) |",
        "| --- | ---: | ---: |",
        (
            f"| Overall accuracy | {receipts_summary['overall_accuracy']:.1%} "
            f"({receipts_summary['correct']}/{receipts_summary['total']}) "
            f"| {baseline_summary['overall_accuracy']:.1%} "
            f"({baseline_summary['correct']}/{baseline_summary['total']}) |"
        ),
        (
            f"| Wrongly said supported (false supported) | {r_fs['rate_of_non_supported']:.1%} "
            f"({r_fs['count']}/{r_fs['non_supported_total']}) "
            f"| {b_fs['rate_of_non_supported']:.1%} "
            f"({b_fs['count']}/{b_fs['non_supported_total']}) |"
        ),
        f"| API / model errors | {receipts_summary['errors']} | {baseline_summary['errors']} |",
        (
            f"| Average latency | {receipts_summary['timing']['avg_seconds']:.2f} s "
            f"| {baseline_summary['timing']['avg_seconds']:.2f} s |"
        ),
        "",
        "## Accuracy by kind",
        "",
        "| Kind | Receipts | Plain LLM |",
        "| --- | ---: | ---: |",
    ]
    all_kinds = sorted(
        set(receipts_summary["accuracy_by_kind"]) | set(baseline_summary["accuracy_by_kind"])
    )
    for kind in all_kinds:
        r_acc = receipts_summary["accuracy_by_kind"].get(kind, {}).get("accuracy", 0.0)
        b_acc = baseline_summary["accuracy_by_kind"].get(kind, {}).get("accuracy", 0.0)
        lines.append(f"| {kind} | {r_acc:.1%} | {b_acc:.1%} |")

    lines.append("")
    return "\n".join(lines)


async def run_baseline(
    claims_path: Path,
    out_dir: Path,
    llm: LLM | None = None,
    concurrency: int = MAX_CONCURRENCY,
) -> dict[str, Any]:
    owns_client = llm is None
    if llm is None:
        config = settings.load()
        if not (config.llm_url and config.llm_key and config.llm_model):
            raise RuntimeError("Missing LLM_BASE_URL, LLM_API_KEY, or LLM_MODEL in .env")
        llm = LLM(config.llm_url, config.llm_key, config.llm_model)

    try:
        claims = load_claims(claims_path)
        sem = asyncio.Semaphore(max(1, min(concurrency, MAX_CONCURRENCY)))
        records = list(await asyncio.gather(*(judge_one(llm, claim, sem) for claim in claims)))
    finally:
        if owns_client:
            await llm.close()

    summary = summarize(records)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "baseline_results.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "baseline_results.md").write_text(render_markdown(summary), encoding="utf-8")

    receipts_json = out_dir / "results.json"
    if receipts_json.exists():
        receipts_summary = json.loads(receipts_json.read_text(encoding="utf-8"))
        (out_dir / "comparison.md").write_text(
            render_comparison(receipts_summary, summary), encoding="utf-8"
        )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the plain-LLM baseline benchmark.")
    parser.add_argument(
        "--claims", type=Path, default=Path("testset/claims.jsonl"), help="Path to claims JSONL"
    )
    parser.add_argument("--out", type=Path, default=Path("bench"), help="Output directory")
    parser.add_argument(
        "--concurrency", type=int, default=MAX_CONCURRENCY, help="Max in-flight (<=2)"
    )
    args = parser.parse_args()
    summary = asyncio.run(run_baseline(args.claims, args.out, concurrency=args.concurrency))
    print(
        f"Baseline done: {summary['correct']}/{summary['total']} correct "
        f"({summary['overall_accuracy']:.1%}), {summary['errors']} errors, "
        f"{summary['false_supported']['count']} false supported."
    )


if __name__ == "__main__":
    main()

"""Run testset/claims.jsonl against the Receipts API and write benchmark reports.

Usage:
    uv run python -m bench.run --api http://localhost:8000 --claims testset/claims.jsonl --out bench
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any

import httpx

EXPECTED_LABELS = ("supported", "contradicted", "no_proof")
ACTUAL_LABELS = ("supported", "contradicted", "no_proof", "no_claims", "error")
MAX_CONCURRENCY = 2
POLL_INTERVAL_SECONDS = 0.5
CLAIM_TIMEOUT_SECONDS = 90.0


def load_claims(path: Path) -> list[dict[str, Any]]:
    claims: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped:
            claims.append(json.loads(stripped))
    return claims


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute accuracy, confusion matrix, false-supported rate, timings, and mistakes."""
    total = len(records)
    correct = sum(
        1
        for r in records
        if r.get("actual") in EXPECTED_LABELS and r.get("actual") == r.get("expected")
    )
    no_claims = sum(1 for r in records if r.get("actual") == "no_claims")
    errors = sum(1 for r in records if r.get("actual") == "error")
    overall_accuracy = (correct / total) if total else 0.0

    by_kind_raw: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        kind = str(rec.get("kind") or "unknown")
        by_kind_raw.setdefault(kind, []).append(rec)

    accuracy_by_kind: dict[str, dict[str, Any]] = {}
    for kind in sorted(by_kind_raw):
        group = by_kind_raw[kind]
        g_total = len(group)
        g_correct = sum(
            1
            for r in group
            if r.get("actual") in EXPECTED_LABELS and r.get("actual") == r.get("expected")
        )
        g_no_claims = sum(1 for r in group if r.get("actual") == "no_claims")
        g_errors = sum(1 for r in group if r.get("actual") == "error")
        accuracy_by_kind[kind] = {
            "total": g_total,
            "correct": g_correct,
            "no_claims": g_no_claims,
            "errors": g_errors,
            "accuracy": (g_correct / g_total) if g_total else 0.0,
        }

    confusion: dict[str, dict[str, int]] = {
        exp: dict.fromkeys(ACTUAL_LABELS, 0) for exp in EXPECTED_LABELS
    }
    for rec in records:
        exp = str(rec.get("expected") or "")
        act = str(rec.get("actual") or "error")
        if exp in confusion:
            confusion[exp][act if act in ACTUAL_LABELS else "error"] += 1

    non_supported = [r for r in records if r.get("expected") != "supported"]
    false_supported_count = sum(1 for r in non_supported if r.get("actual") == "supported")
    false_supported = {
        "count": false_supported_count,
        "non_supported_total": len(non_supported),
        "rate_of_total": (false_supported_count / total) if total else 0.0,
        "rate_of_non_supported": (
            false_supported_count / len(non_supported) if non_supported else 0.0
        ),
    }

    timings = [float(r.get("elapsed_seconds", 0.0)) for r in records]
    avg_seconds = (sum(timings) / total) if total else 0.0
    slowest_rec = max(records, key=lambda r: float(r.get("elapsed_seconds", 0.0)), default=None)
    timing = {
        "avg_seconds": avg_seconds,
        "slowest_seconds": float(slowest_rec.get("elapsed_seconds", 0.0)) if slowest_rec else 0.0,
        "slowest_claim": str(slowest_rec.get("text", "")) if slowest_rec else "",
    }

    mistakes = [
        {
            "text": str(r.get("text", "")),
            "kind": str(r.get("kind", "")),
            "expected": str(r.get("expected", "")),
            "actual": str(r.get("actual", "error")),
            "reason": str(r.get("reason", "")),
            "elapsed_seconds": float(r.get("elapsed_seconds", 0.0)),
            "error": r.get("error"),
        }
        for r in records
        if r.get("actual") != r.get("expected") or r.get("actual") == "error"
    ]

    return {
        "total": total,
        "correct": correct,
        "no_claims": no_claims,
        "errors": errors,
        "overall_accuracy": overall_accuracy,
        "accuracy_by_kind": accuracy_by_kind,
        "confusion": confusion,
        "false_supported": false_supported,
        "timing": timing,
        "mistakes": mistakes,
        "records": records,
    }


def render_markdown(summary: dict[str, Any]) -> str:
    fs = summary["false_supported"]
    timing = summary["timing"]
    lines = [
        "# Receipts Benchmark Results",
        "",
        f"- **Total claims:** {summary['total']}",
        f"- **Correct:** {summary['correct']} ({summary['overall_accuracy']:.1%})",
        f"- **No claims found:** {summary['no_claims']}",
        f"- **API / runner errors:** {summary['errors']}",
        (
            f"- **Wrongly said supported (false supported):** {fs['count']} / "
            f"{fs['non_supported_total']} non-supported claims "
            f"({fs['rate_of_non_supported']:.1%}; {fs['rate_of_total']:.1%} of all claims)"
        ),
        f"- **Average time:** {timing['avg_seconds']:.2f} s",
        f"- **Slowest claim:** {timing['slowest_seconds']:.2f} s ({timing['slowest_claim']})",
        "",
        "## Accuracy per kind",
        "",
        "| Kind | Total | Correct | No claims | Errors | Accuracy |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]

    for kind, stats in summary["accuracy_by_kind"].items():
        lines.append(
            f"| {kind} | {stats['total']} | {stats['correct']} | "
            f"{stats['no_claims']} | {stats['errors']} | {stats['accuracy']:.1%} |"
        )

    lines.extend(
        [
            "",
            "## Expected vs actual labels",
            "",
            "| Expected \\ Actual | supported | contradicted | no_proof | no_claims | error |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for exp in EXPECTED_LABELS:
        row = summary["confusion"][exp]
        lines.append(
            f"| {exp} | {row['supported']} | {row['contradicted']} | "
            f"{row['no_proof']} | {row['no_claims']} | {row['error']} |"
        )

    lines.extend(["", "## Mistakes", ""])
    if not summary["mistakes"]:
        lines.append("None.")
    else:
        for i, m in enumerate(summary["mistakes"], 1):
            detail = m["error"] or m["reason"] or "No reason returned."
            lines.append(
                f"{i}. **[{m['kind']}]** expected `{m['expected']}`, got `{m['actual']}` "
                f"({m['elapsed_seconds']:.2f} s) — {m['text']}  \n   Reason: {detail}"
            )

    lines.append("")
    return "\n".join(lines)


def _pick_label(verdicts: list[dict[str, Any]]) -> tuple[str, str]:
    if not verdicts:
        return "no_claims", "No checkable claims were extracted."
    for verdict in verdicts:
        if verdict.get("label") == "contradicted":
            return "contradicted", str(verdict.get("reason") or "")
    first = verdicts[0]
    label = str(first.get("label") or "")
    reason = str(first.get("reason") or "")
    if label in EXPECTED_LABELS:
        return label, reason
    return "error", f"Unexpected label {label!r}"


async def check_claim(
    client: httpx.AsyncClient,
    base_url: str,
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
            post_resp = await client.post(f"{base_url.rstrip('/')}/api/checks", json={"text": text})
            if post_resp.status_code >= 400:
                return {
                    **base,
                    "actual": "error",
                    "reason": "",
                    "error": f"POST /api/checks returned HTTP {post_resp.status_code}",
                    "elapsed_seconds": round(time.monotonic() - started, 3),
                }
            check_id = post_resp.json()["id"]
            deadline = started + CLAIM_TIMEOUT_SECONDS
            while time.monotonic() < deadline:
                get_resp = await client.get(f"{base_url.rstrip('/')}/api/checks/{check_id}")
                if get_resp.status_code >= 400:
                    return {
                        **base,
                        "actual": "error",
                        "reason": "",
                        "error": f"GET /api/checks/{check_id} returned HTTP {get_resp.status_code}",
                        "elapsed_seconds": round(time.monotonic() - started, 3),
                    }
                data = get_resp.json()
                status = data.get("status")
                if status == "done":
                    actual, reason = _pick_label(data.get("verdicts") or [])
                    return {
                        **base,
                        "actual": actual,
                        "reason": reason,
                        "error": None if actual != "error" else reason,
                        "elapsed_seconds": round(time.monotonic() - started, 3),
                    }
                if status == "failed":
                    return {
                        **base,
                        "actual": "error",
                        "reason": "",
                        "error": str(data.get("error") or "Check failed"),
                        "elapsed_seconds": round(time.monotonic() - started, 3),
                    }
                await asyncio.sleep(POLL_INTERVAL_SECONDS)

            return {
                **base,
                "actual": "error",
                "reason": "",
                "error": f"Timed out after {CLAIM_TIMEOUT_SECONDS:.0f}s",
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            return {
                **base,
                "actual": "error",
                "reason": "",
                "error": str(exc),
                "elapsed_seconds": round(time.monotonic() - started, 3),
            }


async def run_benchmark(
    base_url: str,
    claims_path: Path,
    out_dir: Path,
    concurrency: int = MAX_CONCURRENCY,
) -> dict[str, Any]:
    claims = load_claims(claims_path)
    sem = asyncio.Semaphore(max(1, min(concurrency, MAX_CONCURRENCY)))
    async with httpx.AsyncClient(timeout=30.0) as client:
        records = list(
            await asyncio.gather(*(check_claim(client, base_url, claim, sem) for claim in claims))
        )
    summary = summarize(records)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_dir / "results.md").write_text(render_markdown(summary), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Receipts benchmark.")
    parser.add_argument("--api", default="http://localhost:8000", help="Base URL of Receipts API")
    parser.add_argument(
        "--claims", type=Path, default=Path("testset/claims.jsonl"), help="Path to claims JSONL"
    )
    parser.add_argument("--out", type=Path, default=Path("bench"), help="Output directory")
    parser.add_argument(
        "--concurrency", type=int, default=MAX_CONCURRENCY, help="Max in-flight (<=2)"
    )
    args = parser.parse_args()
    summary = asyncio.run(run_benchmark(args.api, args.claims, args.out, args.concurrency))
    print(
        f"Done: {summary['correct']}/{summary['total']} correct "
        f"({summary['overall_accuracy']:.1%}), {summary['errors']} errors, "
        f"{summary['false_supported']['count']} false supported."
    )


if __name__ == "__main__":
    main()

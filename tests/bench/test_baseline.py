"""Tests for bench.baseline using a stub LLM (no network)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from bench.baseline import BaselineAnswer, render_comparison, run_baseline
from bench.run import summarize
from receipts.engine.llm import LLMError


class _StubLLM:
    def __init__(self, answers: dict[str, BaselineAnswer | Exception]) -> None:
        self._answers = answers

    async def ask(self, system: str, user: str, shape: type[BaselineAnswer]) -> BaselineAnswer:
        for key, value in self._answers.items():
            if key in user:
                if isinstance(value, Exception):
                    raise value
                return value
        return BaselineAnswer(label="no_proof", reason="Not sure.")


def test_run_baseline_and_comparison(tmp_path: Path) -> None:
    claims_file = tmp_path / "claims.jsonl"
    claims_file.write_text(
        "\n".join(
            [
                json.dumps({"text": "Claim A", "kind": "paper", "label": "supported", "proof": ""}),
                json.dumps(
                    {"text": "Claim B", "kind": "paper", "label": "contradicted", "proof": ""}
                ),
                json.dumps(
                    {"text": "Claim C", "kind": "currency", "label": "no_proof", "proof": ""}
                ),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    receipts_summary = summarize(
        [
            {
                "text": "Claim A",
                "kind": "paper",
                "expected": "supported",
                "actual": "supported",
                "reason": "ok",
                "elapsed_seconds": 1.2,
                "error": None,
            },
            {
                "text": "Claim B",
                "kind": "paper",
                "expected": "contradicted",
                "actual": "contradicted",
                "reason": "ok",
                "elapsed_seconds": 1.4,
                "error": None,
            },
            {
                "text": "Claim C",
                "kind": "currency",
                "expected": "no_proof",
                "actual": "no_proof",
                "reason": "ok",
                "elapsed_seconds": 1.0,
                "error": None,
            },
        ]
    )
    (out_dir / "results.json").write_text(json.dumps(receipts_summary), encoding="utf-8")

    stub = _StubLLM(
        {
            "Claim A": BaselineAnswer(label="supported", reason="Looks right."),
            "Claim B": BaselineAnswer(label="supported", reason="Hallucinated yes."),
            "Claim C": LLMError("Model timeout"),
        }
    )

    baseline_summary = asyncio.run(run_baseline(claims_file, out_dir, llm=stub))  # type: ignore[arg-type]
    assert baseline_summary["total"] == 3
    assert baseline_summary["correct"] == 1
    assert baseline_summary["errors"] == 1
    assert baseline_summary["false_supported"]["count"] == 1

    assert (out_dir / "baseline_results.json").exists()
    assert (out_dir / "baseline_results.md").exists()
    comparison_md = (out_dir / "comparison.md").read_text(encoding="utf-8")
    assert "Receipts vs Plain LLM Baseline" in comparison_md
    assert "100.0%" in comparison_md
    assert "33.3%" in comparison_md

    rendered = render_comparison(receipts_summary, baseline_summary)
    assert "Wrongly said supported" in rendered

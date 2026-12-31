"""Tests for bench.run metrics and markdown rendering using made-up results."""

from __future__ import annotations

import pytest

from bench.run import _pick_label, render_markdown, summarize


def test_summarize_maths_with_errors_and_false_supported() -> None:
    records = [
        {
            "text": "Claim 1",
            "kind": "currency",
            "expected": "supported",
            "actual": "supported",
            "reason": "Matched",
            "elapsed_seconds": 1.0,
            "error": None,
        },
        {
            "text": "Claim 2",
            "kind": "currency",
            "expected": "contradicted",
            "actual": "supported",  # false supported!
            "reason": "Wrongly matched",
            "elapsed_seconds": 2.0,
            "error": None,
        },
        {
            "text": "Claim 3",
            "kind": "paper",
            "expected": "no_proof",
            "actual": "no_proof",
            "reason": "Unsettled",
            "elapsed_seconds": 4.0,
            "error": None,
        },
        {
            "text": "Claim 4",
            "kind": "paper",
            "expected": "contradicted",
            "actual": "error",  # API error counts as error, not correct
            "reason": "",
            "elapsed_seconds": 5.0,
            "error": "HTTP 503",
        },
        {
            "text": "Claim 5",
            "kind": "package",
            "expected": "no_proof",
            "actual": "supported",  # second false supported!
            "reason": "Guessed",
            "elapsed_seconds": 3.0,
            "error": None,
        },
    ]

    summary = summarize(records)
    assert summary["total"] == 5
    assert summary["correct"] == 2
    assert summary["errors"] == 1
    assert summary["overall_accuracy"] == pytest.approx(2 / 5)

    assert summary["accuracy_by_kind"]["currency"] == {
        "total": 2,
        "correct": 1,
        "no_claims": 0,
        "errors": 0,
        "accuracy": pytest.approx(0.5),
    }
    assert summary["accuracy_by_kind"]["paper"] == {
        "total": 2,
        "correct": 1,
        "no_claims": 0,
        "errors": 1,
        "accuracy": pytest.approx(0.5),
    }
    assert summary["accuracy_by_kind"]["package"] == {
        "total": 1,
        "correct": 0,
        "no_claims": 0,
        "errors": 0,
        "accuracy": pytest.approx(0.0),
    }

    assert summary["confusion"]["supported"] == {
        "supported": 1,
        "contradicted": 0,
        "no_proof": 0,
        "no_claims": 0,
        "error": 0,
    }
    assert summary["confusion"]["contradicted"] == {
        "supported": 1,
        "contradicted": 0,
        "no_proof": 0,
        "no_claims": 0,
        "error": 1,
    }
    assert summary["confusion"]["no_proof"] == {
        "supported": 1,
        "contradicted": 0,
        "no_proof": 1,
        "no_claims": 0,
        "error": 0,
    }

    # 4 non-supported claims total; 2 wrongly marked supported -> 50% of non-supported, 40% of all.
    assert summary["false_supported"]["count"] == 2
    assert summary["false_supported"]["non_supported_total"] == 4
    assert summary["false_supported"]["rate_of_non_supported"] == pytest.approx(0.5)
    assert summary["false_supported"]["rate_of_total"] == pytest.approx(0.4)

    assert summary["timing"]["avg_seconds"] == pytest.approx(3.0)
    assert summary["timing"]["slowest_seconds"] == pytest.approx(5.0)
    assert summary["timing"]["slowest_claim"] == "Claim 4"

    assert len(summary["mistakes"]) == 3
    mistake_texts = [m["text"] for m in summary["mistakes"]]
    assert mistake_texts == ["Claim 2", "Claim 4", "Claim 5"]

    md = render_markdown(summary)
    assert "## Accuracy per kind" in md
    assert "## Expected vs actual labels" in md
    assert "Wrongly said supported" in md
    assert "Claim 4" in md
    assert "HTTP 503" in md


def test_summarize_empty_records() -> None:
    summary = summarize([])
    assert summary["total"] == 0
    assert summary["overall_accuracy"] == 0.0
    assert summary["false_supported"]["count"] == 0
    assert summary["timing"]["avg_seconds"] == 0.0
    assert "None." in render_markdown(summary)


def test_no_claims_found_counted_separately_from_no_proof() -> None:
    assert _pick_label([]) == ("no_claims", "No checkable claims were extracted.")
    summary = summarize(
        [
            {
                "text": "Unverifiable claim",
                "kind": "general",
                "expected": "no_proof",
                "actual": "no_claims",
                "reason": "No checkable claims were extracted.",
                "elapsed_seconds": 0.5,
                "error": None,
            }
        ]
    )
    assert summary["correct"] == 0
    assert summary["no_claims"] == 1
    assert summary["confusion"]["no_proof"]["no_claims"] == 1
    assert len(summary["mistakes"]) == 1
    assert "No claims found" in render_markdown(summary)

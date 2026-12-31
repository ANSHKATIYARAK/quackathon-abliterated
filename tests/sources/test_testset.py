"""Validation tests for testset/claims.jsonl."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import get_args

from receipts.contracts import Kind, Label

TESTSET = Path(__file__).resolve().parents[2] / "testset" / "claims.jsonl"


def test_claims_jsonl_is_valid_and_balanced() -> None:
    lines = [line for line in TESTSET.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 60

    valid_kinds = set(get_args(Kind))
    valid_labels = set(get_args(Label))
    seen_texts: set[str] = set()
    kinds: Counter[str] = Counter()
    labels: Counter[str] = Counter()

    for line in lines:
        item = json.loads(line)
        assert set(item.keys()) == {"text", "kind", "label", "proof"}
        assert isinstance(item["text"], str) and item["text"].strip()
        assert item["text"] not in seen_texts
        seen_texts.add(item["text"])
        assert item["kind"] in valid_kinds
        assert item["label"] in valid_labels
        assert isinstance(item["proof"], str)
        if item["label"] in {"supported", "contradicted"}:
            assert item["proof"].startswith("http")
        kinds[item["kind"]] += 1
        labels[item["label"]] += 1

    assert set(kinds.keys()) == valid_kinds
    assert labels == {"supported": 20, "contradicted": 20, "no_proof": 20}

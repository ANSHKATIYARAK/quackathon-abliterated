import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from receipts.contracts import Call, CheckResult
from receipts.mock_api import app

SAMPLES = Path(__file__).parents[2] / "samples"
client = TestClient(app)


def test_example_highlights_match_the_text():
    check = CheckResult.model_validate_json((SAMPLES / "ui/check_example.json").read_text("utf-8"))
    for claim in check.claims:
        assert check.text[claim.start : claim.end] == claim.text
    assert [v.claim_id for v in check.verdicts] == [c.id for c in check.claims]
    assert all(v.evidence for v in check.verdicts if v.label != "no_proof")


@pytest.mark.parametrize("path", sorted((SAMPLES / "api").glob("*.json")), ids=lambda p: p.stem)
def test_recorded_requests_fit_the_contract(path):
    Call.model_validate(json.loads(path.read_text("utf-8"))["request"])


def test_mock_api_runs_a_whole_check():
    check_id = client.post("/api/checks", json={"text": "hello"}).json()["id"]
    body = client.get(f"/api/checks/{check_id}/events").text
    assert body.startswith("event: claims")
    assert body.count("event: verdict") == 4
    assert body.rstrip().endswith("event: done\ndata: {}")
    assert client.get("/api/checks/nope").status_code == 404
    assert client.post("/api/checks", json={"text": ""}).status_code == 422

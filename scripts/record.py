"""Save one real API answer as a test sample.

uv run python scripts/record.py company_gleif_tcs '{"route_id":"gleif:get:/lei-records","query":{"page[size]":3}}'
"""

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).parents[1]


def main() -> None:
    name, request = sys.argv[1], json.loads(sys.argv[2])
    lines = (ROOT / ".env").read_text("utf-8-sig").splitlines()
    key = next(x.split("=", 1)[1].strip() for x in lines if x.startswith("PRODUCK_API_KEY="))
    answer = httpx.post(
        "https://agentic.tryproduck.com/api/v1/call",
        headers={"Authorization": f"Bearer {key}"},
        json=request,
        timeout=40,
    )
    data = answer.json()
    if answer.status_code != 200:
        sys.exit(f"Produck refused the call ({answer.status_code}): {json.dumps(data)[:500]}")
    path = ROOT / "samples" / "api" / f"{name}.json"
    text = json.dumps({"request": request, "response": data}, indent=1, ensure_ascii=False)
    path.write_text(text, "utf-8")
    print(f"Saved {path.name}, provider status {data.get('status')}")


if __name__ == "__main__":
    main()

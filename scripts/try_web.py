"""Try the web and service search for real, without the AI model.

uv run python scripts/try_web.py "The Great Wall is visible from the Moon" "weather by city"
"""

import asyncio
import sys

from receipts.engine import settings
from receipts.engine.discover import usable
from receipts.engine.produck import Produck
from receipts.engine.web import best_passages, search


async def main(claim: str, need: str) -> None:
    produck = Produck(settings.load().produck_key)

    async def call(call, fallback_for=None):
        result = await produck.call(call)
        extra = f", replaces {fallback_for}" if fallback_for else ""
        print(f"{call.route_id}: {result.status or result.error}, {result.latency_ms} ms{extra}")
        return result

    for passage in best_passages(claim, await search(claim, call), limit=4):
        print(f"\n{passage.source} ({passage.date})\n  {passage.text[:300]}")
    print("\nOther services Produck suggests:")
    for service in await produck.search(need):
        name = service.get("id") or service.get("providerId")
        routes = await produck.search(need, provider=name)
        print(f"  {name}: {[r['routeId'] for r in routes if usable(r)]}")
    await produck.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main(sys.argv[1], sys.argv[2]))

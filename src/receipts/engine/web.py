"""Find passages on the web: Exa first, Tavily if Exa fails, Firecrawl to read whole pages."""

import json
import math
import os
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from receipts.contracts import Call, CallResult
from receipts.engine.safety import ORDER_WARNING, clean_page, gives_orders

EXA = "exa:post:/search"
TAVILY = "tavily:post:/search"
FIRECRAWL = "firecrawl:post:/scrape"
MAX_PASSAGE = 900

# call(call, fallback_for) -> CallResult. The checker passes this in and records every call.
Caller = Callable[[Call, str | None], Awaitable[CallResult]]


@dataclass
class Passage:
    source: str
    url: str
    text: str
    date: str | None = None
    warning: str | None = None
    record: bool = False  # one flat record from an API, so its fields belong together


@dataclass
class Page:
    url: str
    text: str
    title: str = ""
    date: str | None = None


async def search(query: str, call: Caller, *, disable_exa: bool = False) -> list[Page]:
    """Tavily only counts as a fallback when Exa was really tried and gave nothing."""
    exa_disabled = disable_exa or os.environ.get("RECEIPTS_DISABLE_EXA") == "1"
    if not exa_disabled:
        contents = {"highlights": True, "text": {"maxCharacters": 3000}}
        body = {"query": query, "numResults": 6, "contents": contents}
        result = await call(Call(route_id=EXA, body=body), None)
        pages = exa_pages(result)
        if pages:
            return pages
    fallback_for = None if exa_disabled else EXA
    result = await call(Call(route_id=TAVILY, body={"query": query}), fallback_for)
    return tavily_pages(result)


async def read_page(page: Page, call: Caller) -> Page | None:
    """Fetch the whole page. Firecrawl can answer 200 even when the page did not load."""
    result = await call(
        Call(route_id=FIRECRAWL, body={"url": page.url, "excludeTags": ["nav"]}), None
    )
    data = _dict(_dict(result.body).get("data")) if result.ok else {}
    text = data.get("markdown")
    if result.ok and isinstance(result.body, str):
        text = cut_off_markdown(result.body)
    status = _dict(data.get("metadata")).get("statusCode")
    if not isinstance(text, str) or not text.strip():
        return None
    if isinstance(status, int) and status >= 400:
        return None
    return Page(url=page.url, text=text, title=page.title, date=page.date)


def cut_off_markdown(body: str) -> str | None:
    """Produck cuts replies at 50,000 characters, which breaks the JSON. Keep the text we got."""
    found = re.search(r'"markdown"\s*:\s*"((?:[^"\\]|\\u[0-9a-fA-F]{4}|\\[^u])*)', body)
    if not found:
        return None
    text = json.loads(f'"{found[1]}"', strict=False)
    return text.encode("utf-16", "surrogatepass").decode("utf-16", "ignore")


def exa_pages(result: CallResult) -> list[Page]:
    pages = []
    for item in _results(result):
        highlights = [h for h in item.get("highlights") or [] if isinstance(h, str)]
        text = "\n\n".join([*highlights, str(item.get("text") or "")])
        date = str(item.get("publishedDate") or "")[:10] or None
        pages.append(Page(item["url"], text, str(item.get("title") or ""), date))
    return [p for p in pages if p.text.strip()]


def tavily_pages(result: CallResult) -> list[Page]:
    pages = [
        Page(i["url"], str(i.get("content") or ""), str(i.get("title") or ""))
        for i in _results(result)
    ]
    return [p for p in pages if p.text.strip()]


def _dict(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _results(result: CallResult) -> list[dict]:
    items = _dict(result.body).get("results") if result.ok else None
    if not isinstance(items, list):
        return []
    return [
        i
        for i in items
        if isinstance(i, dict) and str(i.get("url", "")).startswith(("http://", "https://"))
    ]


def best_passages(
    query: str, pages: list[Page], limit: int = 8, per_page: int = 2
) -> list[Passage]:
    """Rank paragraphs by the rare words they share with the claim (BM25)."""
    chunks = [(page, chunk) for page in pages for chunk in split_chunks(clean_page(page.text))]
    if not chunks:
        return []
    bags = [Counter(words(f"{page.title} {chunk}")) for page, chunk in chunks]
    seen_in = Counter(word for bag in bags for word in bag)
    average = sum(sum(bag.values()) for bag in bags) / len(bags) or 1
    wanted = set(words(query))

    def score(bag: Counter) -> float:
        total = 0.0
        for word in wanted & bag.keys():
            rarity = math.log(1 + (len(bags) - seen_in[word] + 0.5) / (seen_in[word] + 0.5))
            length = 0.25 + 0.75 * sum(bag.values()) / average
            total += rarity * bag[word] * 2.5 / (bag[word] + 1.5 * length)
        return total

    ranked = sorted(zip(map(score, bags), chunks, strict=True), key=lambda x: -x[0])
    orders = {id(page) for page in pages if gives_orders(clean_page(page.text))}
    picked, used, seen = [], Counter(), set()
    for points, (page, chunk) in ranked:
        if points <= 0 or used[page.url] >= per_page or chunk in seen or gives_orders(chunk):
            continue
        used[page.url] += 1
        seen.add(chunk)
        picked.append(
            Passage(
                site(page.url),
                page.url,
                chunk,
                page.date,
                ORDER_WARNING if id(page) in orders else None,
            )
        )
        if len(picked) == limit:
            break
    return picked


def split_chunks(text: str) -> list[str]:
    chunks: list[str] = []
    current = ""
    for part in re.split(r"\n\s*\n|(?<=[.!?])\s+(?=[A-Z0-9])", text):
        part = part.strip()
        while len(part) > MAX_PASSAGE:
            cut = part.rfind(" ", 0, MAX_PASSAGE)
            cut = cut if cut > 0 else MAX_PASSAGE
            chunks.append(part[:cut])
            part = part[cut:].strip()
        if len(current) + len(part) + 1 > MAX_PASSAGE:
            chunks.append(current)
            current = ""
        current = f"{current} {part}".strip()
    return [c for c in [*chunks, current] if len(c) > 20]


def words(text: str) -> list[str]:
    return [w for w in re.findall(r"\w+(?:[.,]\d+)*", text.lower()) if len(w) > 1 or w.isdigit()]


LINK = r"\[([^\]]*)\]\((?:[^()]|\([^()]*\))*\)"


def plain_links(markdown: str) -> str:
    """Drop images and menus, and keep only the words of links.

    Only for text we check, never for quotes."""
    text = re.sub("!" + LINK, "", markdown)
    text = re.sub(rf"(?m)^\s*[-*+]\s*{LINK}\s*$", "", text)  # a list line that is only a link
    return re.sub(r"\n{3,}", "\n\n", re.sub(LINK, r"\1", text))


def site(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("/")[0]

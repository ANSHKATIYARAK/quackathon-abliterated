# Receipts

**AI sounds sure even when it's wrong. Receipts checks every claim against a live source and shows you the proof.**

Paste an answer from ChatGPT or any AI tool. Receipts splits it into claims, checks each one, and marks it:

| Label | Meaning |
|---|---|
| **Supported** | A source backs it, and you see the exact words |
| **Contradicted** | A source says something different, and you see the exact words |
| **No proof** | Nothing we checked settles it, so we say that and don't guess |

You can also paste a link, and Receipts checks the page behind it.

Built for Quackathon by team Abliterated, on [Produck's hosted MCP router](https://agentic.tryproduck.com/quickstart).

## How it works

```mermaid
flowchart LR
    A[Pasted text or link] --> B[Split into claims]
    B --> C{Kind of claim}
    C -->|company, paper, package, currency| D[Official sources]
    C -->|anything else| E[Produck search finds a data service]
    D -->|not settled| F[Web search]
    E -->|not settled| F
    D --> G[Verdict with an exact quote]
    E --> G
    F --> G
```

1. An AI model splits the text into claims and works out what each one says.
2. Company, paper, package and currency claims go to official sources. Plain code compares the answer with the claim, so the model has no say in these verdicts.
3. For other claims, Receipts asks Produck's `search` tool for a data service that could settle it.
4. If nothing has settled the claim yet, it searches the web and reads the best pages.
5. The model may pick a quote from a page, but Receipts then checks that the quote is really there, word for word. Made-up quotes are dropped.

## How we use Produck

Every outside data call goes through Produck's MCP `execute` tool with one key.

| Claim | Services |
|---|---|
| Companies | GLEIF, Finnhub |
| Research papers, including retractions | OpenAlex |
| Software packages | OSV, GitHub, and Firecrawl to confirm on npm or PyPI that a version exists |
| Exchange rates, including past dates | Frankfurter |
| Everything else | Any read-only service Produck's `search` finds, then Exa, Tavily and Firecrawl |

One paste can use several of these at once, and the page shows each call as it happens.

## When things go wrong

- **A service is slow or down:** calls are retried with growing waits, and a `retry-after` answer is respected.
- **Exa fails:** Tavily takes over, and the page says so.
- **GitHub refuses:** its API limits shared addresses, so Receipts reads the public GitHub page instead.
- **Every source fails:** the claim is marked "No proof" with the reason, never "Supported".
- **The live connection drops:** the page keeps asking for the saved result until the check ends.
- **Sources disagree:** official records beat web pages. If two equal sources disagree, we show the conflict and don't pick a side.
- **A page tries to give orders to the AI:** hidden text is removed and those passages are skipped.
- **Too many requests:** there are hourly limits per visitor and overall, checked before any paid call.

## Run it

You need [uv](https://docs.astral.sh/uv/), Node 22, a Produck API key, and a key for any OpenAI-compatible model that can reply in JSON.

```
git clone https://github.com/ANSHKATIYARAK/quackathon-abliterated
cd quackathon-abliterated
cp .env.example .env        # then fill it in
uv sync
cd web && npm ci && npm run build && cd ..
uv run python -m uvicorn receipts.api:app --port 8000
```

Open http://localhost:8000. `/api/health` tells you if a key is missing.

| Setting | Example |
|---|---|
| `PRODUCK_API_KEY` | from the Produck dashboard |
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta/openai` |
| `LLM_API_KEY` | your model provider's key |
| `LLM_MODEL` | the exact model name |

With Docker:

```
docker build -t receipts .
docker run --env-file .env -p 8000:8000 receipts
```

## Use it from an AI agent

Receipts is also an MCP server with one tool, `check_claims`, so an agent can check its own answer before sending it:

```json
{
  "mcpServers": {
    "receipts": {
      "command": "uv",
      "args": ["run", "--directory", "/path/to/quackathon-abliterated", "python", "-m", "receipts.mcp_server"]
    }
  }
}
```

## API

| Call | Returns |
|---|---|
| `POST /api/checks` with `{"text": "..."}` or `{"url": "https://..."}` | `{"id": "..."}` |
| `GET /api/checks/{id}` | the result so far |
| `GET /api/checks/{id}/events` | live updates as server-sent events |

## Tests and benchmark

```
uv run python -m pytest -q
```

The tests use recorded API answers, so they need no keys and no network.

`testset/claims.jsonl` has 60 labelled claims: 20 true, 20 false and 20 that can't be proven. With the app running:

```
uv run python -m bench.run          # Receipts
uv run python -m bench.baseline     # the same model with no sources, to compare
```

The report counts "wrongly said supported" separately, because that is the worst mistake a fact checker can make.

### Results

31 December 2026, both with `gemini-3.1-flash-lite`:

| 60 claims | Receipts | Same model, no sources |
|---|---|---|
| Correct | **56 (93%)** | 51 (85%) |
| Wrongly said supported | **1 of 40** | 3 of 40 |
| Errors | 0 | 0 |
| Average time | 14 s | 7 s |

What Receipts got wrong in that run:

- **"Rejected twice before Nature accepted it" was marked supported.** Only the Nature part had been checked. We fixed this after the run: a claim that says more than one database field can show now goes to the web instead. That claim now comes back as "no proof". The table still shows the original run.
- **The value of 1 euro in 1950, and of a "Wakandan credit".** It said "contradicted", because neither currency existed. Our label was "no proof".
- **lodash 4.17.15 has no known security problems.** The web search was down, so it said "no proof" instead of "contradicted".

Things to know about these numbers:

- We fixed bugs that we found with these same 60 claims, so expect a lower score on new ones.
- Scores move by a few claims between runs, because the model and the web change. The run before this one, on slightly older code, got 53 with none wrongly supported.
- Many of the claims are well known, which helps the plain model. It gives no proof for its answers. Receipts gives a quote and a link.

Full reports: [results](bench/results.md), [plain model](bench/baseline_results.md), [comparison](bench/comparison.md).

## Limits

- "Supported" means a source says so. The source itself can be wrong.
- "No known security problems" means OSV lists none. It doesn't prove a package is safe.
- Results are kept in memory, so share links stop working when the server restarts.
- It checks up to 15 claims and 10,000 characters at a time.
- Opinions and predictions are skipped.

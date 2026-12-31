# Receipts: the plan

**Submit by 6 PM on Jan 1. The hard deadline is 8 PM IST.** The name "Receipts" can still change.

## What we're building

You paste an answer from ChatGPT or any AI. Receipts splits it into claims, checks each one against the right live source, and marks it:

- **Supported:** a source backs it, and we show the exact words
- **Contradicted:** a source says something different, and we show the exact words
- **No proof:** nothing we checked settles it. We say so and don't guess

**Pitch:** "AI sounds sure even when it's wrong. Receipts checks every claim against the real source and shows you the proof."

## How the kickoff slides judge us

| They judge | What we show |
|---|---|
| Working product: useful and complete | Anyone can paste text and understand the result |
| Multi-service workflows on Produck MCP | One paste calls several APIs through `search` and `execute` |
| Reliability: errors, auth and retries | Live retries and fallbacks on screen, and a clear message when a source is down |

## How a check works

1. **Split.** An AI model breaks the text into claims and sorts each into a kind.
2. **Plan.** Each kind has a source file that lists which APIs to call.
3. **Call.** The engine sends those calls through Produck's MCP `execute`, with retries.
4. **Read.** The source file turns the answers into evidence with an exact quote.
5. **Judge.** The engine combines the evidence into one label.
6. **Unknown topic.** The engine uses Produck's MCP `search` to find another API or falls back to web search.

| Kind | APIs, all tested on Dec 31 without extra accounts |
|---|---|
| `company` | GLEIF, Finnhub, CompanyEnrich |
| `paper` | OpenAlex, including whether a paper was retracted |
| `package` | OSV, GitHub |
| `currency` | Frankfurter, including past dates |
| `general` | Exa, then Tavily if Exa fails. Firecrawl reads the page. Wikipedia as an extra |

## Facts in a claim

The engine fills `claim.facts`. Any key can be missing.

| Kind | Keys | Values of `field` |
|---|---|---|
| `company` | `name`, `ticker`, `field`, `value` | `country`, `legal_status`, `exchange`, `industry`, `ipo_date`, `market_cap`, `stock_price` |
| `paper` | `title`, `doi`, `author`, `field`, `value` | `exists`, `year`, `author`, `venue`, `cited_by`, `retracted` |
| `package` | `name`, `ecosystem`, `version`, `repo`, `field`, `value` | `exists`, `vulnerable`, `latest_version`, `license`, `stars` |
| `currency` | `base`, `quote`, `date`, `field`, `value` | `rate` |
| `general` | `query` | |

`negated` is `"true"` when the text denies the value ("was not written by X"). Source files ignore it: the engine turns their answer around.

`value` is always text: `"2015"`, `"false"`, `"71.34"`. Dates are `YYYY-MM-DD`.

## API for the web page

| Call | Returns |
|---|---|
| `POST /api/checks` with `{"text": "..."}` | `{"id": "..."}` |
| `GET /api/checks/{id}` | a `CheckResult` |
| `GET /api/checks/{id}/events` | live updates (SSE): `claims`, `call`, `verdict`, `done`, `error` |

The mock API already works this way, with example data.

Highlight claims on the `text` from the `claims` event, not on what was typed, because hidden characters are removed first. Use `text.slice(start, end)`.

## Who does what

| When | Ansh | Hudaifah | Anirudh |
|---|---|---|---|
| **1. By 8 PM Dec 31** | Produck MCP client with retries, claim splitter, web evidence, judging, API | `numbers.py`, currency and paper sources, first 20 test claims | Paste box, highlighted claims, live progress, evidence cards |
| **2. By 1 AM** | Fallbacks, `search` for unknown topics, hidden-text removal, cache, limits | Package and company sources, 60 test claims | Benchmark runner, error and empty screens, phone layout |
| **3. By 2 PM Jan 1** | Put it online, use it as an MCP tool, check a link instead of text, fix what the benchmark finds | Hidden test claims, tricky cases, README | Share page, downloadable report, visual polish |
| **2-6 PM** | Bugs, final merge, submit | README and write-up | Video |

Sleep is 1 AM to 8:30 AM.

**8 PM check:** one real paste must work from the web page to a real verdict. If it doesn't, all three of us fix that before anyone starts row 2.

**2 PM on Jan 1 is the feature freeze.** Anything unfinished stays out.

## Pull requests

1. Make a branch: `hud/paper-source` or `ani/paste-page`. Never push to `main`.
2. One feature per pull request, about 300 lines at most.
3. In the description, write what it does, paste the test result, and say what doesn't work yet.
4. Ansh reviews at **5 PM, 8 PM, 11 PM, 9:30 AM, 12 PM and 2 PM**, and only Ansh merges.
5. Failing tests go back to you to fix.
6. Start the next task while you wait.

## Honest numbers

- Use only results from our own benchmark, and publish the mistakes too.
- Hudaifah keeps 20 test claims off GitHub until the final run, so we can't tune for them.
- Wrongly saying "supported" is our worst mistake. We report it separately.

## Video, under 3 minutes

1. Paste an AI answer that sounds right but contains mistakes.
2. Claims light up live as different APIs answer.
3. Open one contradicted claim, such as a retracted paper, and show the exact proof.
4. Switch one source off. The fallback takes over on screen.
5. Show the benchmark, including what we get wrong.

## Submission

- [ ] Public GitHub repo that works from a clean copy
- [ ] Video of 3 minutes or less
- [ ] Short write-up: what it does and how it uses Produck
- [ ] Live link (optional, but we want it)

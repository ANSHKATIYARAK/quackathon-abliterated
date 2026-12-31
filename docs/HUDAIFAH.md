# Hudaifah: official sources and test claims

You make Receipts trustworthy. Your code decides whether official data backs a claim, and your test claims show how often we're right.

**Your folders:** `src/receipts/sources/`, `testset/`, `samples/api/`, `tests/sources/`

## Set up (10 minutes)

1. Accept the GitHub invite.
2. Install [Git](https://git-scm.com) and [uv](https://docs.astral.sh/uv/).
3. Run:

```
git clone https://github.com/ANSHKATIYARAK/quackathon-abliterated.git
cd quackathon-abliterated
uv sync
uv run python -m pytest -q
```

All tests should pass. Then open the folder in Antigravity and paste this first:

> Read AGENTS.md, docs/PLAN.md, docs/HUDAIFAH.md and src/receipts/contracts.py. You are working for Hudaifah. Only edit Hudaifah's folders. Summarise the rules back to me, then wait.

You don't need an API key to start. Real answers are saved in `samples/api/`.

## The loop, for every task

1. `git switch main`, `git pull`, then `git switch -c hud/task-name`
2. Paste the task's prompt into Antigravity.
3. Read the code. Check that it only touched your folders.
4. Run `uv run python -m pytest -q`, `uv run ruff check .` and `uv run ruff format .`
5. `git add` your files, `git commit -m "Add paper source"`, `git push -u origin HEAD`
6. Open a pull request, paste the test result and message Ansh.

## How a source file works

Each one has two plain functions. The engine makes the calls in between, so your code never uses the internet.

```python
def plan(claim: Claim) -> list[Call]: ...
def read(claim: Claim, results: list[CallResult]) -> list[Evidence]: ...
```

## Tasks, in order

### 1. `numbers.py` (do this first, everything uses it)

> Create src/receipts/sources/numbers.py with a function same_number(claimed: str, actual: float, live: bool = False) -> bool. Read claimed values such as "71.34", "1,200", "$3.5 trillion", "2 million" and "about 5%". It matches when the actual value rounds to the claimed value at the precision the claim uses. If live is true, also accept a difference of up to 2%, because prices move. If the text can't be read as a number, raise ValueError. Add tests in tests/sources, including near misses that must not match.

### 2. `currency.py`

> Create src/receipts/sources/currency.py with plan and read. Use frankfurter:get:/rates with query base, quotes and date when the claim has a date, otherwise frankfurter:get:/rate/{base}/{quote}. Use the samples that start with currency_. Compare with same_number. Rates aren't published on weekends and holidays, so if the returned date differs from the one asked for, add a warning. Return unclear when the call failed or a fact is missing.

### 3. `paper.py`

> Create src/receipts/sources/paper.py with plan and read. With a DOI, use openalex:get:/works/{id} with the id https://doi.org/THE_DOI. Otherwise use openalex:get:/works with the query keys search and per-page. Use the samples that start with paper_. Only accept a search result when its title really matches. Support the fields exists, year, author, venue, cited_by and retracted. If is_retracted is true, always add the warning "This paper was retracted", whatever the claim is about. A 404 for a DOI means this DOI was not found in OpenAlex. A 429 means unclear.

### 4. `package.py`

> Create src/receipts/sources/package.py with plan and read. Use osv:post:/v1/query for the field vulnerable, and GitHub routes for latest_version, license, stars and exists. Use the samples that start with package_. In OSV, an empty body means no known problems were found. It doesn't prove the package is safe, so say exactly that in why. GitHub returns 301 when a repo has moved, as facebook/react does: treat that as unclear with a warning.

### 5. `company.py`

> Create src/receipts/sources/company.py with plan and read. Use gleif:get:/lei-records for country and legal_status, finnhub:get:/stock/profile2 for exchange, industry, ipo_date and market_cap, and finnhub:get:/quote for stock_price. Finnhub needs a ticker, so skip it when there isn't one. Use the samples that start with company_. GLEIF returns several companies with similar names: only use one whose legal name matches, and return unclear if more than one matches with different answers. Check the units of market_capitalization before comparing.

### 6. Test claims

Write these yourself and check each answer by hand. Save one claim per line in `testset/claims.jsonl`:

```json
{"text": "lodash 4.17.15 has no known security problems.", "kind": "package", "label": "contradicted", "proof": "https://osv.dev/vulnerability/GHSA-29mw-wpgm-hmr9"}
```

- 60 in total, with 20 done by 8 PM. Cover all five kinds.
- About a third each of `supported`, `contradicted` and `no_proof`.
- Include sneaky ones: right paper with the wrong year, right company with the wrong country, "not", and numbers that are nearly right.
- Write **20 more and keep them on your laptop**. Send them only for the final run.

### 7. README and write-up (Jan 1)

What it does, how to run it, a diagram, how we use Produck's `search` and `execute`, the benchmark, and what it gets wrong.

## Getting more samples

Create your own key at https://agentic.tryproduck.com/quickstart. Copy `.env.example` to `.env` and paste the key after `PRODUCK_API_KEY=`. Never send it in chat or commit it. Then run this in Git Bash:

```
uv run python scripts/record.py paper_retracted '{"route_id":"openalex:get:/works","query":{"filter":"is_retracted:true","per-page":1}}'
```

## Done means

- Every source has tests for: supported, contradicted, missing facts, 404, 429 and an empty answer
- Every quote is copied from the response
- Nothing crashes on a strange response

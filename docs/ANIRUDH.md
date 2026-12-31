# Anirudh: the web page, benchmark and video

You build what the judges see. The page has to make sense within five seconds, and the benchmark has to show that it works.

**Your folders:** `web/`, `bench/`, `tests/bench/`

## Set up (10 minutes)

1. Accept the GitHub invite.
2. Install [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org) LTS.
3. Run:

```
git clone https://github.com/ANSHKATIYARAK/quackathon-abliterated.git
cd quackathon-abliterated
uv sync
uv run python -m pytest -q
uv run python -m uvicorn receipts.mock_api:app --port 8000 --reload
```

The last command runs a fake API with example data, so you can build the whole page before the real engine is ready. Leave it running and see it at http://localhost:8000/docs.

Open the folder in Antigravity and paste this first:

> Read AGENTS.md, docs/PLAN.md, docs/ANIRUDH.md, src/receipts/contracts.py and samples/ui/check_example.json. You are working for Anirudh. Only edit Anirudh's folders. Summarise the rules back to me, then wait.

## The loop, for every task

1. `git switch main`, `git pull`, then `git switch -c ani/task-name`
2. Paste the task's prompt into Antigravity.
3. Open the page and click everything yourself. Check that it only touched your folders.
4. Run `npm run build` in `web/`. For the benchmark, also run `uv run python -m pytest -q`, `uv run ruff check .` and `uv run ruff format .`
5. `git add` your files, `git commit -m "Add paste page"`, `git push -u origin HEAD`
6. Open a pull request with a screenshot and message Ansh.

## Tasks, in order

### 1. Paste page

> In web/, set up Vite with React and TypeScript. Send /api to http://localhost:8000 in development. Build one page: a large text box, a Check button and an example button that fills in the text from samples/ui/check_example.json. On submit, call POST /api/checks, then open the events stream for that id. Write TypeScript types that match contracts.py exactly. Use plain CSS and no component library.

### 2. Highlighted claims and live progress

> After submitting, show the pasted text with each claim highlighted, using its start and end positions. Claims start grey and turn green for supported, red for contradicted and amber for no proof when their verdict arrives. Always show a word or icon as well as the colour. Beside the text, show a live list of API calls: service name, time taken, number of tries, and "Exa failed, used Tavily instead" when fallback_for is set.

### 3. Evidence cards

> Clicking a claim opens its card: the label, the reason, and each piece of evidence with the source name, exact quote, date, warnings and a link. Warnings such as "This paper was retracted" must stand out. Show when sources disagree. Show all text as plain text, never as HTML, because it comes from other websites. Only make a link clickable if it starts with http:// or https://. It must work with only a keyboard.

### 4. Error, empty and phone screens

> Add clear screens for: no claims found, text too long, the API is down, the live stream drops (then load GET /api/checks/{id}), and one source failing while the rest work. Make everything work at 375 px wide.

### 5. Benchmark

> In bench/run.py, read testset/claims.jsonl, send each claim to the real API and compare the label with the right answer. Write bench/results.json and bench/results.md with: accuracy per kind, a table of expected against actual labels, how often we wrongly said supported, average and slowest time, and every mistake. Send at most 2 claims at a time. If a claim fails because of an API error, count it as an error, not as correct. Add tests with made-up results that check the maths.

Also run the same claims through a plain AI model without our tool, so there's something to compare with. Ask Ansh for this once the model key is set up.

### 6. Share and download

> Add a page at /c/{id} that opens a finished check, and a button that downloads the result as a readable report with all the links.

### 7. Video (Jan 1, 2 PM to 5 PM)

Follow the five steps in `docs/PLAN.md`. Keep it under 3 minutes, record at 1080p, and do a full practice run first. Use real results only, never the example data.

## Look and feel

- Clean and serious, like a good newspaper. No purple gradients and no robot pictures.
- The pasted text is the main thing on the page.
- A stranger should understand the result without reading instructions.

## Done means

- The whole flow works with a keyboard and on a phone
- A failed source never breaks the page
- Every number in the video comes from `bench/results.md`

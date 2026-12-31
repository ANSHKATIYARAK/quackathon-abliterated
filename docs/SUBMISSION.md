# Submission write-up

## Receipts

AI answers sound equally sure whether they are right or wrong. People paste them into reports, code and homework without checking, because checking every sentence by hand takes too long.

Receipts does the checking. Paste an AI answer or a link, and it splits the text into claims, checks each one against a live source, and marks it supported, contradicted or no proof. Every verdict comes with the exact words from the source and a link. If nothing settles a claim, it says so and doesn't guess.

**How it uses Produck.** Every outside data call goes through Produck's hosted MCP router with one key. A single paste can call OpenAlex for a paper, OSV and GitHub for a software package, GLEIF and Finnhub for a company, and Frankfurter for an exchange rate, all at the same time. For topics we didn't plan for, Receipts uses Produck's `search` tool to find a service that could answer, then calls it with `execute`. Exa, Tavily and Firecrawl cover the open web.

**Why you can trust the verdicts.** For official sources, plain code compares the record with the claim, not an AI model. For web pages, the model may suggest a quote, but we drop it unless those exact words are on the page.

**What happens when things fail.** Calls are retried, Tavily takes over when Exa fails, and the page shows this live. If every source is down, the claim is marked "no proof" with the reason. It is never marked as supported.

Receipts is also an MCP server, so other AI agents can check their own answers before they send them.

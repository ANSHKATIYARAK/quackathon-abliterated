# Video script

Keep it under 3 minutes. Aim for 2:30. Record at 1080p with the browser zoomed to about 150%, because the text is small on a big screen.

**Before recording:** run each example twice on the live app. Only record results you have seen it give. If a service is down that day, pick another example.

| Time | On screen | Say |
|---|---|---|
| 0:00 | An AI answer in a chat window | "AI sounds just as sure when it's wrong. This answer has mistakes in it. Can you spot them?" |
| 0:12 | The Receipts page. Click the **Retracted paper** example, then **Check** | "This is Receipts. Paste any AI answer, and it checks every claim against a live source." |
| 0:25 | Claims light up and the calls appear on the right | "It splits the text into claims and calls the right services through Produck's MCP router, all at once." |
| 0:45 | Open the claim that the paper was never retracted | "This paper was retracted. Here is the record, the exact words, and the link." |
| 1:05 | Run the **Vulnerable package** example and open the lodash claim | "It works for code too. The AI said this version is safe. OSV lists known problems." |
| 1:25 | Run a claim that can't be proven | "When nothing settles a claim, it says so. It doesn't guess." |
| 1:40 | Show the fallback: see below | "When a service fails, it retries, then moves to another one, and shows you that it did." |
| 2:00 | The benchmark table | Read our real numbers, including what we got wrong |
| 2:20 | The GitHub page and the live link | "One key, many services, and proof for every claim. That's Receipts, built on Produck." |

## Showing the fallback honestly

Switching Exa off with `RECEIPTS_DISABLE_EXA=1` only shows "Tavily", not "Exa failed", because Exa didn't fail. If you use the switch, say "I've switched Exa off, and Tavily answers instead". Never say it crashed.

## Before you upload

- [ ] Under 3 minutes
- [ ] No API key, `.env` file, email or private chat on screen
- [ ] The numbers match `bench/results.md`
- [ ] The link opens in a private window

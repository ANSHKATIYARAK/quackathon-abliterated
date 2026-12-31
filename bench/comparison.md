# Receipts vs Plain LLM Baseline

| Metric | Receipts (Produck MCP) | Plain LLM (no tools) |
| --- | ---: | ---: |
| Overall accuracy | 93.3% (56/60) | 85.0% (51/60) |
| Wrongly said supported (false supported) | 2.5% (1/40) | 7.5% (3/40) |
| API / model errors | 0 | 0 |
| Average latency | 14.27 s | 7.43 s |

## Accuracy by kind

| Kind | Receipts | Plain LLM |
| --- | ---: | ---: |
| company | 100.0% | 100.0% |
| currency | 83.3% | 75.0% |
| general | 100.0% | 100.0% |
| package | 91.7% | 66.7% |
| paper | 91.7% | 83.3% |

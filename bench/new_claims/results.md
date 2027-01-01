# Receipts Benchmark Results

- **Total claims:** 32
- **Correct:** 30 (93.8%)
- **No claims found:** 0
- **API / runner errors:** 1
- **Wrongly said supported (false supported):** 0 / 18 non-supported claims (0.0%; 0.0% of all claims)
- **Average time:** 15.72 s
- **Slowest claim:** 90.27 s (The Eiffel Tower was completed in 1889.)

## Accuracy per kind

| Kind | Total | Correct | No claims | Errors | Accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| company | 6 | 6 | 0 | 0 | 100.0% |
| currency | 5 | 5 | 0 | 0 | 100.0% |
| general | 9 | 7 | 0 | 1 | 77.8% |
| package | 6 | 6 | 0 | 0 | 100.0% |
| paper | 6 | 6 | 0 | 0 | 100.0% |

## Expected vs actual labels

| Expected \ Actual | supported | contradicted | no_proof | no_claims | error |
| --- | ---: | ---: | ---: | ---: | ---: |
| supported | 12 | 0 | 1 | 0 | 1 |
| contradicted | 0 | 11 | 0 | 0 | 0 |
| no_proof | 0 | 0 | 7 | 0 | 0 |

## Mistakes

1. **[general]** expected `supported`, got `error` (90.27 s) — The Eiffel Tower was completed in 1889.  
   Reason: Timed out after 90s
2. **[general]** expected `supported`, got `no_proof` (75.73 s) — Python 3.0 was released in December 2008.  
   Reason: We couldn't reach any source, so this wasn't checked.

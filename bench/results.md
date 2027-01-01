# Receipts Benchmark Results

- **Total claims:** 60
- **Correct:** 56 (93.3%)
- **No claims found:** 0
- **API / runner errors:** 0
- **Wrongly said supported (false supported):** 0 / 40 non-supported claims (0.0%; 0.0% of all claims)
- **Average time:** 13.56 s
- **Slowest claim:** 61.39 s (Bengaluru is the capital of the Indian state of Tamil Nadu.)

## Accuracy per kind

| Kind | Total | Correct | No claims | Errors | Accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| company | 12 | 12 | 0 | 0 | 100.0% |
| currency | 12 | 10 | 0 | 0 | 83.3% |
| general | 12 | 11 | 0 | 0 | 91.7% |
| package | 12 | 11 | 0 | 0 | 91.7% |
| paper | 12 | 12 | 0 | 0 | 100.0% |

## Expected vs actual labels

| Expected \ Actual | supported | contradicted | no_proof | no_claims | error |
| --- | ---: | ---: | ---: | ---: | ---: |
| supported | 20 | 0 | 0 | 0 | 0 |
| contradicted | 0 | 20 | 0 | 0 | 0 |
| no_proof | 0 | 4 | 16 | 0 | 0 |

## Mistakes

1. **[currency]** expected `no_proof`, got `contradicted` (5.14 s) — On 2 January 2020, 1 Wakandan credit was worth 42 Indian rupees.  
   Reason: The passage states that there is no exchange rate for the Wakandan credit, contradicting the claim that a specific exchange rate exists.
2. **[currency]** expected `no_proof`, got `contradicted` (32.97 s) — On 1 January 1950, 1 euro was worth 1.05 US dollars.  
   Reason: The euro did not exist as a currency on 1 January 1950, as it was only introduced in 1999.
3. **[package]** expected `no_proof`, got `contradicted` (40.20 s) — The package left-pad 1.3.0 is guaranteed to be 100% free of any undiscovered zero-day bugs.  
   Reason: Security reviews explicitly state they make no guarantees regarding completeness or the discovery of all defects.
4. **[general]** expected `no_proof`, got `contradicted` (56.09 s) — The third-floor printer in Building B ran out of cyan toner at 3:15 PM yesterday.  
   Reason: The third-floor printer in Building B is described as being near room B382 and no information is provided regarding it running out of cyan toner.

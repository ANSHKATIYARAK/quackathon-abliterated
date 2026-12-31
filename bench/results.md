# Receipts Benchmark Results

- **Total claims:** 60
- **Correct:** 56 (93.3%)
- **No claims found:** 0
- **API / runner errors:** 0
- **Wrongly said supported (false supported):** 1 / 40 non-supported claims (2.5%; 1.7% of all claims)
- **Average time:** 14.27 s
- **Slowest claim:** 66.97 s (An unpublished 2024 internal lab manuscript titled "Quantum Toast Dynamics" has 50 citations.)

## Accuracy per kind

| Kind | Total | Correct | No claims | Errors | Accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| company | 12 | 12 | 0 | 0 | 100.0% |
| currency | 12 | 10 | 0 | 0 | 83.3% |
| general | 12 | 12 | 0 | 0 | 100.0% |
| package | 12 | 11 | 0 | 0 | 91.7% |
| paper | 12 | 11 | 0 | 0 | 91.7% |

## Expected vs actual labels

| Expected \ Actual | supported | contradicted | no_proof | no_claims | error |
| --- | ---: | ---: | ---: | ---: | ---: |
| supported | 20 | 0 | 0 | 0 | 0 |
| contradicted | 0 | 19 | 1 | 0 | 0 |
| no_proof | 1 | 2 | 17 | 0 | 0 |

## Mistakes

1. **[currency]** expected `no_proof`, got `contradicted` (17.02 s) — On 2 January 2020, 1 Wakandan credit was worth 42 Indian rupees.  
   Reason: The passage states that no exchange rate exists for the Wakandan credit, which contradicts the claim that it had a specific value in Indian rupees.
2. **[currency]** expected `no_proof`, got `contradicted` (5.67 s) — On 1 January 1950, 1 euro was worth 1.05 US dollars.  
   Reason: The euro did not exist as a currency in 1950, so it could not have had a value in US dollars at that time.
3. **[paper]** expected `no_proof`, got `supported` (1.03 s) — The paper "Deep learning" (DOI 10.1038/nature14539) was rejected twice before Nature accepted it.  
   Reason: OpenAlex lists the venue as Nature.
4. **[package]** expected `contradicted`, got `no_proof` (56.11 s) — lodash 4.17.15 has no known security problems.  
   Reason: We couldn't reach any source, so this wasn't checked.

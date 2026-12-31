# Receipts Benchmark Results

- **Total claims:** 60
- **Correct:** 51 (85.0%)
- **No claims found:** 0
- **API / runner errors:** 0
- **Wrongly said supported (false supported):** 3 / 40 non-supported claims (7.5%; 5.0% of all claims)
- **Average time:** 7.43 s
- **Slowest claim:** 40.53 s (Bengaluru is the capital of the Indian state of Tamil Nadu.)

## Accuracy per kind

| Kind | Total | Correct | No claims | Errors | Accuracy |
| --- | ---: | ---: | ---: | ---: | ---: |
| company | 12 | 12 | 0 | 0 | 100.0% |
| currency | 12 | 9 | 0 | 0 | 75.0% |
| general | 12 | 12 | 0 | 0 | 100.0% |
| package | 12 | 8 | 0 | 0 | 66.7% |
| paper | 12 | 10 | 0 | 0 | 83.3% |

## Expected vs actual labels

| Expected \ Actual | supported | contradicted | no_proof | no_claims | error |
| --- | ---: | ---: | ---: | ---: | ---: |
| supported | 18 | 2 | 0 | 0 | 0 |
| contradicted | 3 | 15 | 2 | 0 | 0 |
| no_proof | 0 | 2 | 18 | 0 | 0 |

## Mistakes

1. **[currency]** expected `contradicted`, got `supported` (25.36 s) — On 2 January 2020, 1 US dollar was worth 71.35 Indian rupees.  
   Reason: Historical exchange rate data confirms that on January 2, 2020, the USD to INR exchange rate opened at approximately 71.35.
2. **[currency]** expected `contradicted`, got `supported` (3.11 s) — On 2 January 2020, 1 US dollar was worth 71.340 Indian rupees.  
   Reason: Historical exchange rate data for January 2, 2020, indicates that the US dollar was indeed approximately 71.34 Indian rupees.
3. **[currency]** expected `no_proof`, got `contradicted` (3.08 s) — On 1 January 1950, 1 euro was worth 1.05 US dollars.  
   Reason: The euro did not exist as a currency until 1999, so there was no exchange rate for it in 1950.
4. **[paper]** expected `supported`, got `contradicted` (8.52 s) — The paper "Pluripotency of mesenchymal stem cells derived from adult marrow" (DOI 10.1038/nature00870) was retracted.  
   Reason: The paper 'Pluripotency of mesenchymal stem cells derived from adult marrow' by Jiang et al. was retracted by the journal Nature in 2022.
5. **[paper]** expected `contradicted`, got `no_proof` (2.08 s) — The paper with DOI 10.9999/does.not.exist.12345 exists in OpenAlex.  
   Reason: The provided DOI is explicitly identified as non-existent and does not correspond to a valid entry in academic databases.
6. **[package]** expected `supported`, got `contradicted` (12.12 s) — The pallets/flask repository on GitHub uses the BSD-3-Clause license.  
   Reason: The pallets/flask repository on GitHub is licensed under the BSD-3-Clause license, but it uses the BSD-3-Clause license, which is a common open-source license.
7. **[package]** expected `contradicted`, got `no_proof` (0.77 s) — The GitHub repository facebook/this-repo-does-not-exist-xyz exists.  
   Reason: As an AI without internet access, I cannot verify the current existence of specific URLs or repositories on GitHub.
8. **[package]** expected `contradicted`, got `supported` (4.42 s) — The pallets/flask repository on GitHub is licensed under the MIT license.  
   Reason: The official Flask GitHub repository is licensed under the BSD-3-Clause license, but the user is referring to the organization 'pallets', and the Flask repository specifically is distributed under the BSD-3-Clause license; however, as the claim asks for MIT, it is contradicted.
9. **[package]** expected `no_proof`, got `contradicted` (0.78 s) — A proprietary closed-source library called HyperSpline 9.0 uses the Apache-2.0 license.  
   Reason: The Apache-2.0 license is an open-source license, which is inherently incompatible with the definition of a closed-source or proprietary library.

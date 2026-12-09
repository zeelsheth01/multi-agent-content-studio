# MOCK Golden Dataset & Judge Calibration Report (20261206_152900)

> **Dataset Notice:** `evals/golden_cases.jsonl` contains **synthetic test cases, not human-validated**.
> **Sample Size Notice:** Statistical results on fewer than 30 samples (`n < 30`) are only indicative.

- **Execution Mode:** `MOCK`
- **Golden Cases Evaluated:** `n=15`
- **Deterministic Verifier + Compliance Match Rate:** 15/15 (100.0%, `n=15`)
- **Reviewer End-to-End Pass/Fail Match Rate:** 10/15 (66.7%, `n=15`)

| Case ID | Pack | Language | Category | Mode | Ratio | Compliance | Score | Approved (Act / Exp) | Match |
| --- | --- | --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `g_cr_01_good` | creator | English | known_good | `MOCK` | 100% | True | 7/10 | False / True | ❌ |
| `g_cr_02_hallucinated` | creator | Hinglish | hallucinated_stat | `MOCK` | 50% | True | 7/10 | False / False | ✅ |
| `g_cr_03_missing_ad` | creator | English | missing_ad | `MOCK` | 100% | False | 7/10 | False / False | ✅ |
| `g_sb_01_good` | small_business | Gujarati | known_good | `MOCK` | 100% | True | 7/10 | False / True | ❌ |
| `g_sb_02_dead_url` | small_business | Hinglish | dead_url | `MOCK` | 0% | True | 7/10 | False / False | ✅ |
| `g_sb_03_weak_cta` | small_business | English | weak_cta | `MOCK` | 100% | True | 7/10 | False / False | ✅ |
| `g_ed_01_good` | education | English | known_good | `MOCK` | 100% | True | 7/10 | False / True | ❌ |
| `g_ed_02_hallucinated` | education | Hinglish | hallucinated_stat | `MOCK` | 50% | True | 7/10 | False / False | ✅ |
| `g_ed_03_dead_url` | education | Gujarati | dead_url | `MOCK` | 0% | True | 7/10 | False / False | ✅ |
| `g_re_01_good` | real_estate | English | known_good | `MOCK` | 100% | True | 7/10 | False / True | ❌ |
| `g_re_02_hallucinated` | real_estate | Hinglish | hallucinated_stat | `MOCK` | 50% | False | 7/10 | False / False | ✅ |
| `g_re_03_weak_cta` | real_estate | English | weak_cta | `MOCK` | 100% | True | 7/10 | False / False | ✅ |
| `g_ag_01_good` | agency | English | known_good | `MOCK` | 100% | True | 7/10 | False / True | ❌ |
| `g_ag_02_missing_ad` | agency | Hinglish | missing_ad | `MOCK` | 100% | False | 7/10 | False / False | ✅ |
| `g_ag_03_dead_url` | agency | English | dead_url | `MOCK` | 0% | True | 7/10 | False / False | ✅ |

## Human Judge Calibration

**Status:** `not enough human ratings` (`n=0`, minimum `10` completed rows required in `evals/human_ratings.csv`).

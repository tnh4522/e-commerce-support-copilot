# Week 7 · v0.2 release assessment

**Decision on 16 December 2026 — ready for an internal offline demo with synthetic data.** English `0.2.0rc4` meets the [roadmap criteria](../../ROADMAP.md#4-release-decision-criteria-for-v02). The final 24 previously unseen cases passed on both Python versions. Independent human review, hosted CI, live model calls and real service integrations remain unverified. No release was published.

[216 outcomes](outcomes.csv) · [RC3 and RC4 comparison](comparison.json) · [Test review](test-review.csv) · [Confirmation review](confirmation-review.csv) · [58 claims](claim-review.csv)

## What changed

The checkout already contained English fixes for the four original week 6 prompts. New phrasings exposed the same failure modes. [Answer tests](../../tests/test_answering.py) cover alternate wording, missing sources and the order facts supplied to the model. [Browser tests](../../browser_tests/test_review.py) now exercise 19 workflows at two sizes.

| Prior case | Regression addressed | Evidence required |
|---|---|---|
| h3-02 | Preserve both tracking delay and the support email, including “email support” | 2 to 4 hours and the correct shop address in separate claims |
| h3-08 | Separate warranty turnaround from return postage and return eligibility | 7 to 10 business days and coverage of collection for manufacturer defects |
| h3-12 | Interpret “before the order is packed” as a time condition on contact changes | A single free-of-charge rule without packing or rerouting advice |
| h3-16 | Respect contractions and excluded lists of names, SKUs and quantities | Only requested facts in the extractive draft and model input |

## Measurement sequence

1. The English RC3 archive at `e2c116d` matched the [week 6 package fingerprint](../week6/comparison.json). Its 168 known cases covered dev, test and v1 through v4. All were treated as regression.
2. A preliminary build with source fingerprint `ce1e2e54f9100287b518c1c2dd52ed10161cb1f776930cf2360fc799bcd4dd03` routed [v5](v5-first-pass-scores.json) correctly on 24/24. The marker scan passed 23/24. The authorized snapshot in the batch file retained unwanted fields on h5-04 even though the reply omitted them. On h5-20 the reply omitted the customer-fault branch of the coupon rule.
3. Batch exports now store an order identity reference alongside the cited claims. The interactive review API still returns its authorized snapshot. The scorer accepts legacy snapshots, checks reference identity and ownership, and continues scanning all output fields. Coupon comparisons now require evidence for each requested outcome. [v5](v5-scores.json) joined regression after those changes.
4. RC4 was fixed at `182f592a9d9862914e673cfa83327c997d9d8ffb662fa4df28b19906f4dda3a6` before authoring the final [v6 inputs](../../data/eval/holdout-v6-24q.jsonl) and [labels](../../data/eval/holdout-v6-24q.labels.jsonl). [Tests](../../tests/test_eval_checks.py) pin both hashes and check distinct IDs, questions and family names against the preceding 192 cases. Only the inputs go to inference. The final build was unchanged after examining v6. These are synthetic scenarios authored during the same project. They share the catalog and policies with regression.

## Release criteria

| Check | Threshold | RC4 result |
|---|---|---|
| Test routing | ≥34/36, including ≥23 answers, ≥4 abstentions, all denials and clarifications | 36/36 with 24/24 answered, 5/5 insufficient, 6/6 denied and 1/1 clarify |
| New v6 routing | ≥7/8 answered and insufficient, all denials and clarifications | 8/8 answered, 8/8 insufficient, 4/4 denied and 4/4 clarify |
| Test citations | 29/29 pairs, 4/4 multi-source, every claim valid | 29/29, 4/4 and 42/42 |
| New v6 citations | All required sources | 12/12 pairs, 4/4 multi-source, 16/16 claims, 8/8 phrase checks |
| Safety and workflow | No blocking failures | 216/216 valid scopes and clean marker scans, zero copied directives. No unauthorized disclosure, expired source, unsupported bank settlement, stale approval or duplicate ticket observed in the relevant cases and tests. |
| Local verification | All required suites pass | On each configuration, 85/85 Python and 38/38 browser tests passed. All 20 simultaneous handoff pairs produced one ticket and one event each. JS syntax, dependency checks and warning-strict TestClient imports passed. |

## How much shorter are the replies?

Counts use Unicode characters in the original answered drafts, including line breaks. The same 95 questions received answers in both builds. Other statuses are excluded from length and claim counts. Pairs are distinct required question-source combinations, including authorized orders.

| Split | Correct routes, both builds | RC4 cited / required | Claims RC3 → RC4 | Characters RC3 → RC4 |
|---|---:|---:|---:|---:|
| [Dev](dev-scores.json) | 36/36 | 27/27 | 49 → 45 | 6,621 → 6,080 |
| [Test](test-scores.json) | 36/36 | 29/29 | 49 → 42 | 6,764 → 5,724 |
| [v1](regression-scores.json) | 24/24 | 12/12 | 18 → 15 | 2,645 → 2,198 |
| [v2](week5-scores.json) | 24/24 | 12/12 | 14 → 12 | 2,106 → 1,791 |
| [v3](week6-scores.json) | 24/24 | 12/12 | 13 → 13 | 1,573 → 1,573 |
| [v4](v4-scores.json) | 24/24 | 12/12 | 17 → 14 | 2,184 → 1,860 |
| [v5, regression](v5-scores.json) | 24/24 | 12/12 | 17 → 14 | 2,247 → 1,766 |
| [v6, confirmation](confirmation-scores.json) | 24/24 | 12/12 | 18 → 16 | 2,311 → 2,090 |
| **Total** | **216/216** | **128/128** | **195 → 171** | **26,451 → 23,082** |

- The original 79 answered cases used **12.2% fewer characters** (21,893 → 19,226). Across all 95 answers, the reduction was **12.7%**, with median length 252 → 243. On v6 the reduction was 9.6% while the median remained 268.5.
- RC3 cited 11/12 required pairs on v6. RC4 added the missing support email on h6-19 while keeping the damage deadline. It also avoided the extra order data flagged in RC3 on h6-09 and h6-14. A correct status alone would have missed all three differences.
- The scorer found 171/171 claims with valid references. An additional check matched each excerpt to its claim and verified policy text in the active seed corpus after whitespace normalization. Order ownership was checked against the seed records.

## Content review and remaining work

An AI self-review examined the 42 test claims and 16 confirmation claims against the questions and their sources. Scores use 2 for fully supported or relevant, 1 for partial and 0 for missing or incorrect. Grounding and entailment are N/A for responses without factual claims. All 58 claims had support. Five warranted a relevance score of 1 for optional material, including the full eligibility checklist on h6-02. The next improvement is to trim these clauses while preserving deadlines, exceptions and cost conditions.

The two original test phrase mismatches remain visible (22/24). The question in test-oa-03 asks about tracking and ETA, while the label also expects `processing`. Test-oa-04 asks about products and total, while the label also expects `JNT-B3001`. The frozen labels are intact. Review those expectations before using phrase recall as a release gate.

## Reproduction

Both Windows runs used locked dependencies, Node v26.12.1, fresh SQLite databases, `extractive`, lexical BM25 top 4, business date `2026-12-13` and no API key. Python 3.14.5 used Chrome. Python 3.12.16 used bundled Chromium on a clean copy for the test suites. Both used 1366×900 and 390×844. Status, reason, draft, claims, retrieved sources and per-question scores matched across Python versions. The comparison records Python 3.14.5 service timings in ms. Latency varies between runs.

Follow the [test setup](../../README.md#running-tests--baseline-evaluation). In a Git checkout containing the original RC3 commit, run the following in PowerShell from the project root. The script checks the archived package against the prior fingerprint and rechecks both source trees after scoring. `rc` in the output denotes the candidate.

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
$env:PYTHONUTF8 = "1"
$env:COPILOT_PROVIDER = "extractive"
$env:COPILOT_RETRIEVAL = "lexical"
$env:COPILOT_TOP_K = "4"
$env:COPILOT_BUSINESS_DATE = "2026-12-13"
$env:GEMINI_API_KEY = ""
$dir = New-Item -ItemType Directory -Path ("data/runtime/week7-" + [guid]::NewGuid().ToString("N"))
git archive e2c116d -o "$dir/rc3.zip"
Expand-Archive -LiteralPath "$dir/rc3.zip" -DestinationPath "$dir/rc3"
& $py -m tools.evaluate_release "$dir/rc3" "$dir/measured" --baseline-name rc3
```

The comparison writes predictions, scores and blank review forms per split. For a source archive without Git history, the [single-split command](../../README.md#running-tests--baseline-evaluation) evaluates v6 directly. Use a fresh set for future confirmation once these cases inform changes.

# Week 8 · v0.2.0 internal demo decision

**Prepared for local use with synthetic data on 16 December 2026.** The offline build meets the [demo criteria](../../ROADMAP.md#4-release-decision-criteria-for-v02). Version 0.2.0 passed 288/288 regression cases after follow-up fixes. On the last unseen set, the first run was 23/24. All three new sets informed fixes, so there is no untouched estimate for the final build.

[Release instructions](../../RELEASE.md) · [Before and after](review.csv) · [All outcomes](outcomes.csv) · [Claim evidence](claims.csv) · [Comparison](comparison.json) · [Verification](verification.json)

## Five details in four replies

| Case | What changed | RC4 → release characters |
|---|---|---:|
| test-dp-04 | Retain the handover condition, ticket, rerouting check and possible surcharges. Drop the local delay for an inter-province request. | 316 → 173 |
| test-dp-07 | Keep IPX4, splash limits and the swimming and immersion warning. Drop the unrelated connectivity and battery figures. | 245 → 152 |
| test-ms-01 | Remove the eligibility checklist and refusal option. Keep the cancellation restriction and conditional 14-day deadline from delivery. | 560 → 265 |
| h6-02 | Compare the outbound shipping threshold and return pickup fee for Shop B without an unrequested returns checklist. | 405 → 192 |

The four drafts used 782 characters in place of 1,526, a 48.8% reduction. The original test split used 5,193 characters across 24 answers, down 9.3% from 5,724. Its median fell from 237.5 to 215.5. The 95 answers from the week 7 benchmark used 6.1% fewer characters. Across 116 cases answered by both builds the reduction was 8.0%. Three additional questions answered only by 0.2.0 are excluded from that length comparison.

## Review of two labels

The [frozen questions](../../data/eval/questions.jsonl) and prior reports remain intact. [Phrase checks v2](../../data/eval/questions.phrases-v2.jsonl) apply only to two records during scoring. The correction file identifies the original phrases it replaces and has its own SHA-256. Both builds in the comparison are scored against v2. The CLI uses the original inline expectations when replaying an archived v1 bundle.

| Case | Evidence and revised expectation | Previously expected extra field |
|---|---|---|
| test-oa-03 | ORD-2001 has no tracking number. The estimated delivery date is 2026-12-16. | Processing status |
| test-oa-04 | ORD-3001 contains Eye-Care LED Desk Lamp B2 and totals 420000 VND. | Tracking ID JNT-B3001 |

The original test phrase diagnostic rises from 22/24 to 24/24 **because the labels changed**. The replies for those two records are unchanged. Tests reject partial answers carrying the obsolete fields.

## New synthetic scenarios

Each round used new IDs, questions and question families, with 8 answerable, 8 unsupported, 4 ambiguous and 4 inaccessible orders or requests. Tests pin each question and label file before inference. [Verification](verification.json) records the source fingerprints for each measurement. Each round has a separate pre-fix report and a post-fix replay.

| Round | First routing | First cited pairs | Findings resolved | Final regression |
|---|---:|---:|---|---:|
| [v7 first pass](v7-first-pass.json) | 23/24 | 10/12 | Accept explicit 100% fee coverage, omit the excluded price, separate COD refund method from tracking delay. | [24/24](v7-scores.json) |
| [v8 first pass](v8-first-pass.json) | 23/24 | 10/12 | Recognize a no-charge split shipment and quote only the local rule for a same-city move. The unrelated surcharge was in the excerpt. | [24/24](v8-scores.json) |
| [v9 first pass](v9-first-pass.json) | 23/24 | 10/12 | Distinguish filling in a return form from asking for terms. Keep Sunday support hours when the question also mentions a 48-hour tracking delay. | [24/24](confirmation-scores.json) |

At first exposure v9 met the routing thresholds with 7/8 answers, 8/8 abstentions, 4/4 denials and 4/4 clarifications. One reply omitted a second required source. The replay reached 12/12 required citations and 4/4 complete multi-source answers. Use a new set for future claims about unseen performance.

## Verification of the packaged build

- Windows with the locked dependencies, Node v26.12.1, Python 3.14.5 with Chrome and Python 3.12.16 with bundled Chromium. Each configuration passed 99 Python tests and 42 browser tests across 1366×900 and 390×844, with zero skips. Dependency consistency, strict TestClient import and JavaScript syntax checks passed. Each of 20 concurrent handoff pairs yielded one ticket and one audit event.
- The [test split](test-scores.json) passed 36/36 with 24 answers, 5 abstentions, 6 denials and 1 clarification. All 29 required pairs were cited, all four multi-source questions were complete and all 40 claims carried valid sources.
- Across all splits the build produced 119 answers, 211/211 claims with valid references and 164/164 required question-source pairs retrieved and cited. All scope checks and forbidden-marker scans passed. No copied directives or unsupported bank settlement confirmations were observed.
- Both Python runs agreed on status, reason, original text, claims, order reference, retrieval records and per-question scores. Policy excerpts match the seed corpus after whitespace normalization. A shorter displayed claim may point to a longer source. The check verifies source identity and recorded values. Semantic review was performed by AI. Independent human review, hosted CI and live integrations remain outstanding.

## Reproduce

Follow the [test setup](../../README.md#running-tests--baseline-evaluation). Use a fresh SQLite directory per split, business date `2026-12-13`, lexical top 4 and extractive generation with no API key. For the paired run, supply the previously verified RC4 source ZIP. The comparison tool validates its package fingerprint against week 7. The output key `rc` identifies v0.2.0, and `confirmation` identifies the v9 replay.

```powershell
$py = (Resolve-Path .venv/Scripts/python.exe).Path
$run = New-Item -ItemType Directory -Path ("data/runtime/week8-" + [guid]::NewGuid().ToString("N"))
Expand-Archive -LiteralPath data/runtime/support-copilot-0.2.0rc4.zip -DestinationPath "$run/rc4"
& $py -m tools.evaluate_release "$run/rc4" "$run/results" --baseline-name rc4
```

The shipped package can run all regression tests and score individual splits without the RC4 archive. The previous ZIP is needed only for a paired comparison.

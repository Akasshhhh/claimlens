# ClaimLens evaluation report

Generated offline from the four saved artifact directories. No provider, database, or network call is made by `make report`.

Source revision `a0020d06e0d71fbe83fd43236cdec3b33983d8b6` · model `gpt-5-mini-2025-08-07` · dataset `long-brand-answers-50-v4` · facts `speaker-catalogue-v4` · evaluator `sentence-spans-and-labels-v4`.

## Protocol

`G` = gold sentences, `P` = accepted predictions, `M` = exact span matches, `C` = exact matches with the correct label. Extraction precision = `M/P`, recall = `M/G`, F1 = `2M/(P+G)`. Joint precision = `C/P`, recall = `C/G`, F1 = `2C/(P+G)`. Coverage = `C/G`. Macro F1 is the unweighted mean of per-label F1 over supported, contradicted, and unknown. Answer errors are terminal: they emit no predictions, and all gold claims for that answer remain in `G` as misses. Check-split quality fields are `null` because the labels are not available to this offline report.

## Development: official end-to-end metrics (all 40 scheduled answers)

| Metric | v1 | v2 | Delta |
|---|---:|---:|---:|
| Answers OK | 22/40 | 26/40 | +4 |
| Errors | 18 | 14 | -4 |
| Gold claims (G) | 376 | 376 | +0 |
| Predictions (P) | 201 | 231 | +30 |
| Exact spans (M) | 201 | 231 | +30 |
| Correct labels (C) | 192 | 217 | +25 |
| Extraction precision | 1.0000 | 1.0000 | +0.0000 |
| Extraction recall | 0.5346 | 0.6144 | +0.0798 |
| Extraction F1 | 0.6967 | 0.7611 | +0.0644 |
| Joint precision | 0.9552 | 0.9394 | -0.0158 |
| Joint recall | 0.5106 | 0.5771 | +0.0665 |
| Joint F1 (headline) | 0.6655 | 0.7150 | +0.0495 |
| Coverage (C/G) | 0.5106 | 0.5771 | +0.0665 |
| Macro label F1 | 0.6656 | 0.7144 | +0.0489 |

### Uncertainty

Observed joint-F1 delta `0.049480`. Paired bootstrap over answers (paired_answer_aggregate): estimate `0.049480`, 95% CI [`-0.078667`, `0.176501`] from 2000 resamples over 40 answers, seed 0. The interval includes zero, so the development difference is not statistically conclusive.

## Per-label development results

| Label | v1 precision | v1 recall | v1 F1 | v2 precision | v2 recall | v2 F1 | Delta F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| supported | 0.9545 | 0.5250 | 0.6774 | 0.9444 | 0.5667 | 0.7083 | +0.0309 |
| contradicted | 0.9242 | 0.5083 | 0.6559 | 0.8861 | 0.5833 | 0.7035 | +0.0476 |
| unknown | 0.9855 | 0.5000 | 0.6634 | 0.9875 | 0.5809 | 0.7315 | +0.0681 |

## Completion and error analysis

| Run | Scheduled | OK | Errors | Error rate | Error types | Predictions |
|---|---:|---:|---:|---:|---|---:|
| v1-development | 40 | 22 | 18 | 45.0% | provider_timeout: 18 | 201 |
| v2-development | 40 | 26 | 14 | 35.0% | invalid_output: 1, provider_timeout: 13 | 231 |
| v1-check | 10 | 5 | 5 | 50.0% | provider_timeout: 5 | 44 |
| v2-check | 10 | 9 | 1 | 10.0% | provider_timeout: 1 | 83 |

Provider-attempt diagnostics from the sanitized exchange logs:

- **v1-development**: turn 1, attempt 1: TimeoutError (8); turn 2, attempt 1: TimeoutError (22); turn 2, attempt 2: TimeoutError (18)
- **v2-development**: turn 1, attempt 1: TimeoutError (5); turn 2, attempt 1: TimeoutError (21); turn 2, attempt 2: TimeoutError (13)
- **v1-check**: turn 2, attempt 1: TimeoutError (7); turn 2, attempt 2: TimeoutError (5)
- **v2-check**: turn 2, attempt 1: TimeoutError (2); turn 2, attempt 2: TimeoutError (1)

## Exploratory: completed answers only

These quality metrics restrict the split to answers that completed with status `ok`. They are exploratory, not the headline protocol: the subset is selected by a post-outcome condition and differs between versions.

| Run | Completed answers | Gold claims (G) | Predictions (P) | Extraction P/R/F1 | Joint P/R/F1 | Coverage | Macro F1 |
|---|---:|---:|---:|---|---|---:|---:|
| v1 completed only | 22/40 | 201 | 201 | 1.0000 / 1.0000 / 1.0000 | 0.9552 / 0.9552 / 0.9552 | 0.9552 | 0.9549 |
| v2 completed only | 26/40 | 239 | 231 | 1.0000 / 0.9665 / 0.9830 | 0.9394 / 0.9079 / 0.9234 | 0.9079 | 0.9229 |

### Shared completed subset (both versions returned `ok`)

On the 18 answers completed by both versions (gold claims G=163, predictions P=163 per run), joint F1 is 0.9509 for v1 and 0.9571 for v2 (delta +0.0061). The full 40-answer gain is therefore concentrated in answers where the versions differ in completion status.

## Check split (labels held out)

| Run | Scheduled | OK | Errors | Predictions | Quality metrics |
|---|---:|---:|---:|---:|---|
| v1-check | 10 | 5 | 5 | 44 | None (labels unavailable) |
| v2-check | 10 | 9 | 1 | 83 | None (labels unavailable) |

## Claim state transitions (development)

65 gold claims moved to `correct` and 40 moved away from `correct` between v1 and v2. These transitions include answer-level completion changes and are not a pure prompt-effect measurement.

## Limitations

- Only 40 development answers and 10 check answers are available; the paired bootstrap interval includes zero even on development.
- Only one saved live run exists per version and split; run-to-run variance was not measured.
- Completion differs between v1 and v2 (22/40 vs 26/40 development) and the shared-completed subset shows only a small difference; the headline gain is not evidence of a general quality improvement.
- The cause of the provider timeouts is not proven. The 15-second per-request limit was kept in the original artifacts; later code disables hidden SDK retries so the explicit one-retry policy is the only retry layer.
- Check-split labels are unavailable offline, so no check quality metric is reported.
- The v2 prompt and the shared deterministic validation/filter changes are confounded relative to the earlier historical frozen runs; both corrected final runs share one source revision and differ in prompt version.

## Reproduction

```bash
make test
make verify
make report
```

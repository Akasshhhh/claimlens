# Metrics audit

This audit was recomputed offline from the four canonical artifacts and the
local input CSVs (whose SHA-256 hashes match `evidence/MANIFEST.json`). No
provider or model call was made. Reproduce with:

```bash
make verify
make report
```

## Definitions

For one labeled split: `G` = gold claim sentences, `P` = accepted predictions,
`M` = exact span matches, `C` = exact span matches whose label is also correct.

- Extraction precision `M/P`, recall `M/G`, F1 `2M/(P+G)`.
- Joint precision `C/P`, recall `C/G`, F1 `2C/(P+G)`.
- Coverage `C/G` (identical to joint recall).
- Macro label F1: unweighted mean of per-label F1 across `supported`,
  `contradicted`, and `unknown`. For each label, `TP` is an exact match with
  the correct label; predicted positives include every accepted prediction with
  that label (including unmatched spans); actual positives include every gold
  claim with that label. Zero denominators yield zero.
- Zero denominators are zero when the split has gold claims; an empty scheduled
  split has `null` quality fields.
- An answer error is terminal: it contributes no predictions, and every gold
  claim for that answer remains in `G` as a miss. Errors are never converted
  to `unknown` labels.
- Matching requires answer ID, identical start/end offsets, and exact quote
  equality. Check-split quality fields remain `null`.

## Recomputed development metrics (all 40 scheduled answers, official protocol)

| Metric | v1 | v2 | Delta |
|---|---:|---:|---:|
| Answers OK | 22/40 | 26/40 | +4 |
| Errors | 18 | 14 | -4 |
| Gold claims (G) | 376 | 376 | 0 |
| Predictions (P) | 201 | 231 | +30 |
| Exact spans (M) | 201 | 231 | +30 |
| Correct labels (C) | 192 | 217 | +25 |
| Extraction precision | 1.000000 | 1.000000 | 0 |
| Extraction recall | 0.534574 | 0.614362 | +0.079787 |
| Extraction F1 | 0.696707 | 0.761120 | +0.064413 |
| Joint precision | 0.955224 | 0.939394 | -0.015830 |
| Joint recall / coverage | 0.510638 | 0.577128 | +0.066489 |
| Joint F1 | 0.665511 | 0.714992 | +0.049480 |
| Macro label F1 | 0.665583 | 0.714444 | +0.048861 |

Stored metrics in `artifacts/v1-development-corrected-final/report.json` and
`artifacts/v2-development-corrected-final/report.json` match a fresh
`evaluate_split` recomputation exactly (see `make verify`). The check reports
(`artifacts/v1-check-corrected-final/report.json`,
`artifacts/v2-check-corrected-final/report.json`) retain predictions/errors
and keep every gold-derived quality field `null`.

Per-label development F1:

| Label | v1 F1 | v2 F1 | Delta |
|---|---:|---:|---:|
| supported | 0.677419 | 0.708333 | +0.030914 |
| contradicted | 0.655914 | 0.703518 | +0.047604 |
| unknown | 0.663415 | 0.731481 | +0.068067 |

## Paired bootstrap audit and fix

The previous implementation resampled each answer's per-answer joint F1 and
bootstrapped the mean of those paired differences. That estimand is an
unweighted mean of per-answer F1 values, not the split-level micro joint F1
reported in the headline, so its estimate (`+0.068996`) did not equal the
reported aggregate delta (`+0.049480`). The old 95% interval was
`[-0.086781, +0.220426]`.

The fixed implementation:

1. Requires both inputs to cover the same split and the same scheduled answer
   IDs (no silent intersection).
2. Resamples scheduled answers with replacement (`2000` resamples, seed `0`).
3. Recomputes the aggregate micro joint F1 `2*C/(P+G)` on each resampled set
   for both versions from per-answer `C`, `P`, and `G` counts.
4. Uses the observed aggregate delta as the point estimate and percentile
   interpolation for the two-sided 95% interval.
5. Keeps the numeric-sequence path as a separate mean-difference utility.

New result for v1 → v2 on development: estimate `+0.049480`, 95% CI
`[-0.078667, +0.176501]`, 40 answers, 2000 resamples, seed 0. The interval
still includes zero, so the development gain is not statistically conclusive.
The pre-fix generated comparison is preserved at
`evidence/archive/v1-v2-final-comparison-pre-bootstrap-fix.json` for
transparency.

## Completion and error breakdown

| Run | Scheduled | OK | Errors | Error types | Predictions |
|---|---:|---:|---:|---|---:|
| v1 development | 40 | 22 | 18 | 18 provider_timeout | 201 |
| v2 development | 40 | 26 | 14 | 13 provider_timeout, 1 invalid_output | 231 |
| v1 check | 10 | 5 | 5 | 5 provider_timeout | 44 |
| v2 check | 10 | 9 | 1 | 1 provider_timeout | 83 |

Every terminal provider timeout occurred on turn 2 after the first attempt
timed out and the single retry also timed out. Turn-1 timeouts were recovered
by the bounded retry (8 in v1 development, 5 in v2 development). See
`docs/failure-analysis.md` for attempt diagnostics and the provider-path
fixes.

## Exploratory: completed answers only

These are **not** the headline protocol and must not be substituted for it.
They restrict each run to answers with status `ok`; the completed subset
differs by version and is selected post-outcome.

| Run | Completed answers | G | P | Extraction P/R/F1 | Joint P/R/F1 | Coverage | Macro F1 |
|---|---:|---:|---:|---|---|---:|---:|
| v1 development | 22/40 | 201 | 201 | 1.0000 / 1.0000 / 1.0000 | 0.9552 / 0.9552 / 0.9552 | 0.9552 | 0.9549 |
| v2 development | 26/40 | 239 | 231 | 1.0000 / 0.9665 / 0.9830 | 0.9394 / 0.9079 / 0.9234 | 0.9079 | 0.9229 |

On the 18 answers completed by both versions (G = 163, P = 163 per run), joint
F1 is `0.950920` for v1 and `0.957055` for v2, a delta of `+0.006135`. The
headline `+0.049480` gain is therefore concentrated in answers whose
completion status changed between the two runs, not in a broad quality
improvement on common answers. Completion differences also mean some v2-only
gains come from answers that errored in v1 and vice versa.

## Conclusion

The official end-to-end development delta is positive but small and its
paired-bootstrap interval includes zero. Completion rates differ materially
between versions (22/40 vs 26/40), the shared-completed subset delta is only
`+0.006135`, only one run per version is saved, and the check-split labels are
unavailable offline. The evidence supports a descriptive improvement in the
saved runs, not a conclusive claim that v2 is better. A live multi-repeat run
with the same protocol, fixed settings, and pre-registered answer-level
aggregation would be needed to separate prompt effects from provider
completion variance.

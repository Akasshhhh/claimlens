# Project history and provenance

ClaimLens is an applied evaluation project for extracting and classifying
catalogue-grounded factual claims from long AI answers. This note records the
provenance needed to interpret the saved artifacts; detailed metrics and
failure analysis live in [`metrics-audit.md`](metrics-audit.md),
[`failure-analysis.md`](failure-analysis.md), and
[`../reports/claimlens-report.md`](../reports/claimlens-report.md).

## Data and task definition

- Dataset version: `long-brand-answers-50-v4` (50 answers: A01–A40 development,
  A41–A50 held-out check; 376 labeled development claim sentences).
- Fact catalogue version: `speaker-catalogue-v4` (132 rows for six models).
- Evaluator version: `sentence-spans-and-labels-v4`.
- The three supplied CSVs are local inputs and are not committed. Their
  SHA-256 hashes are recorded in [`../evidence/MANIFEST.json`](../evidence/MANIFEST.json);
  `evidence/verify-output.txt` and the reports retain the provenance.
- Check-split labels are not present in the repository. Check artifacts save
  predictions, errors, counts, timing, and versions with all gold-derived
  quality fields set to `null`.

## Model runs

The four canonical runs in [`../artifacts/`](../artifacts/README.md) used
source revision `a0020d06e0d71fbe83fd43236cdec3b33983d8b6`:

| Run | Artifact | Run ID |
|---|---|---|
| v1 development | `artifacts/v1-development-corrected-final` | `1d30770a-933b-4982-83be-875d24c02682` |
| v2 development | `artifacts/v2-development-corrected-final` | `4ade6dff-2f02-40b3-8b25-72985c0ca141` |
| v1 check | `artifacts/v1-check-corrected-final` | `cbcc20f2-b4c8-4c2d-8718-76bd3a69002a` |
| v2 check | `artifacts/v2-check-corrected-final` | `2f8469ef-e735-4eee-bb01-9b9a8dff7865` |

Shared provider settings: OpenAI `gpt-5-mini-2025-08-07`, reasoning effort
`minimal`, completion-token cap `2000`, `15.0` second per-request timeout,
at most two attempts per turn (one retry), at most three model turns, global
provider concurrency `3`, and serialized post-tool completion turns.

The v1 prompt is the baseline. The v2 prompt makes one targeted policy change:
it excludes sentences that are only advice, instructions, or opinions even when
they mention a product, purchase, or buying context. Both corrected final runs
share the same source revision and differ by prompt hash. The earlier
development analysis that motivated this change is retained at
[`../evidence/analysis/v1-development-final-turn-gated-analysis.json`](../evidence/analysis/v1-development-final-turn-gated-analysis.json).

The corrected runs also include shared deterministic validation and
advice/instruction filtering changes made after earlier live runs. Those
historical runs and diagnostic smokes are preserved unchanged under
[`../artifacts/superseded/`](../artifacts/README.md); they are excluded from
the canonical comparison. In particular, the earlier frozen development runs
completed 37/40 answers while the corrected runs completed 22/40 and 26/40;
the cause is not established.

## Evidence layout

- `evidence/MANIFEST.json`: hash manifest for the canonical artifacts, prompts,
  selected evidence files, and local CSV hashes when present.
- `evidence/final-run-summary.json`: canonical run summaries.
- `evidence/v1-v2-final-comparison.json`: regenerated comparison using the
  answer-level aggregate bootstrap (see `docs/metrics-audit.md`).
- `evidence/langfuse/langfuse-evidence.md`: sanitized Langfuse confirmation
  counts; raw remote payload exports and prompts are not retained.
- `evidence/archive/`: pre-fix comparison evidence retained for transparency.
- `artifacts/superseded/`: earlier diagnostic/frozen runs preserved as failure
  and development evidence; path references inside older raw evidence files to
  an old `artifacts/<name>` directory correspond to
  `artifacts/superseded/<name>` in the current tree.

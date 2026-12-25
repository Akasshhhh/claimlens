# ClaimLens evidence audit

## Scope

This is an offline audit of the four canonical corrected-final artifact sets.
It starts no provider, model, API server, database, or Langfuse request. The
executable checks are `evidence/audit/repository_audit.py` and `make verify`;
the summary/comparison/manifest generator is
`evidence/audit/regenerate_evidence.py` and the static report generator is
`make report`.

Canonical artifacts:

```text
artifacts/v1-development-corrected-final/
artifacts/v2-development-corrected-final/
artifacts/v1-check-corrected-final/
artifacts/v2-check-corrected-final/
```

Earlier diagnostic and frozen runs are preserved under
`artifacts/superseded/` and are excluded from the canonical comparison.
`evidence/MANIFEST.json` is a selected-evidence hash manifest, not a hash of
the whole repository tree.

## Current findings

| Area | Status | Evidence |
|---|---|---|
| Four canonical artifact sets | verified | Each has complete metadata, outcomes, predictions, report, exchanges, trace receipts, and one terminal outcome per scheduled answer. |
| Corrected v1/v2 provenance | verified | Both development and both check runs use source `a0020d06…`; prompt hashes differ between v1/v2. |
| Development comparison | verified with limitations | Observed joint-F1 delta `+0.049480`; aggregate paired bootstrap 95% CI `[-0.078667, +0.176501]` includes zero. |
| Metric recomputation | verified | `make verify` recomputes all four artifacts from saved outcomes/gold and matches stored metrics exactly. |
| Advice/instruction policy | verified for saved canonical runs | Both development reports have zero unmatched accepted predictions; historical failed injection canaries remain preserved. |
| Check-split isolation | verified | Check reports retain predictions/errors and keep all gold-derived metrics/IDs null. |
| Retry/concurrency/validation | verified offline | Tests cover timeout retry/terminal handling, 429/5xx retry, non-retryable auth/malformed output, concurrency ceiling, gold isolation, bounds, IDs, quotes, Unicode, overlap, and reason normalization. |
| PostgreSQL/API integration | verified | Real PostgreSQL + FastAPI integration tests include a configured end-to-end fake-provider path for classify, evaluation runs, persistence, retrieval, and retry/timeout behavior. |
| Langfuse local receipts/verifier | verified | Canonical runs have non-empty local receipts and no verifier-error file; sanitized remote confirmation covers all 100 trace IDs. Full raw remote payload exports are not retained. |
| Manifest/evidence freshness | verified | Selected manifest entries match current bytes/SHA-256 after regeneration. |

## Run facts

| Run | Scheduled | OK | Errors | Predictions | Joint F1 | Error types |
|---|---:|---:|---:|---:|---:|---|
| v1 development | 40 | 22 | 18 | 201 | 0.665511 | 18 provider timeouts |
| v2 development | 40 | 26 | 14 | 231 | 0.714992 | 13 provider timeouts; 1 invalid output |
| v1 check | 10 | 5 | 5 | 44 | null | 5 provider timeouts |
| v2 check | 10 | 9 | 1 | 83 | null | 1 provider timeout |

Check quality is intentionally `null`, not zero. Exact answer IDs and messages
are in `evidence/final-run-summary.json` and each artifact's `outcomes.json`.
The completed-only exploratory analysis is in `docs/metrics-audit.md` and
`reports/claimlens-report.md`.

## Verification commands and receipts

```text
make test                         -> offline suite (PostgreSQL tests skip without DATABASE_URL)
make verify                       -> manifest + four-artifact metric verification
make report                       -> regenerates reports/claimlens-report.{md,html}
DATABASE_URL=... pytest tests/integration/test_api_postgres.py tests/api
docker build --tag claimlens:local .
```

Receipts and machine-readable records:

- `evidence/pytest-output.txt`
- `evidence/verify-output.txt`
- `evidence/final-run-summary.json`
- `evidence/v1-v2-final-comparison.json`
- `evidence/MANIFEST.json`
- `evidence/submission/final-provenance.json`
- `evidence/archive/v1-v2-final-comparison-pre-bootstrap-fix.json`

## Preserved historical evidence

Old frozen-tag, failed, and exploratory artifact directories were moved to
`artifacts/superseded/` without deleting them. Older raw evidence files may
still use their pre-move `artifacts/<name>` paths; those map to
`artifacts/superseded/<name>` in the current tree.

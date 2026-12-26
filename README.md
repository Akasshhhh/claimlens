# ClaimLens

[![CI](https://github.com/Akasshhhh/claimlens/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/Akasshhhh/claimlens/actions/workflows/ci.yml)

ClaimLens extracts and classifies catalogue-grounded factual product claims from long AI answers. It returns exact source spans and classifies each sentence as `supported`, `contradicted`, or `unknown` against a supplied product-fact catalogue.

## Architecture at a glance

```mermaid
flowchart LR
  D[answers.csv + brand_facts.csv] --> L[loaders] --> A[ClaimAgent]
  A -->|get_brand_facts| T[brand fact lookup]
  T --> A
  A --> V[exact span + label validation]
  V --> O[AnswerOutcome / predictions]
  O --> E[evaluator / metrics artifacts / DB]
  A -.-> LF[Langfuse traces]
```

Detailed request flow:

```text
answers.csv + question
        │
        ▼
┌──────────────────────────────┐    get_brand_facts(brand_id)    ┌────────────────────┐
│ ClaimAgent (prompts v1/v2)   │ ──────────────────────────────▶ │ CsvFactStore       │
│ ≤3 model turns, strict JSON  │ ◀────────────────────────────── │ brand_facts.csv    │
│ span validation/filtering    │      catalogue rows             └────────────────────┘
└──────────────┬───────────────┘
               │ validated claims / terminal answer outcomes
               ▼
┌──────────────────────────────┐
│ AsyncExecutor                │  3 concurrent provider attempts, 15 s per request,
│ timeout + one bounded retry  │  failure-isolated answers, serialized post-tool turns
└──────────────┬───────────────┘
               ▼
┌──────────────────────────────┐    exact span + label scoring     ┌────────────────────┐
│ Harness                      │ ─────────────────────────────────▶ │ artifacts/         │
│ evaluator, comparison, CI    │    paired answer bootstrap         │ reports/           │
└──────────────┬───────────────┘                                    └────────────────────┘
               ▼
┌──────────────────────────────┐
│ FastAPI (thin routes)        │  POST /classify
│ + PostgreSQL repository      │  POST /evaluation-runs · GET /evaluation-runs/{id}
└──────────────────────────────┘
```

## Problem

Given a multi-sentence answer about speaker products, extract every complete factual claim sentence, preserve its exact Unicode span, and classify it using only the supplied catalogue facts. The harness scores extraction and classification jointly and keeps missing claims, extra predictions, wrong labels, and answer-level errors in the denominators. The project also saves reproducible run artifacts, supports a thin FastAPI/PostgreSQL service, and records optional Langfuse traces.

## Quick start (offline, no API key)

Python 3.12.7 is pinned in `.python-version`; dependencies are locked in `requirements.lock`.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock
make lint
make test
make verify
make report
```

- `make lint` runs Ruff over the agent, runner, providers, harness, API, and test packages.
- `make test` runs the deterministic unit/API tests. Tests that require PostgreSQL skip when `DATABASE_URL` is not set.
- `make verify` checks the evidence manifest hashes and re-scores all four canonical artifacts offline. It uses the embedded report gold when local CSVs are absent and additionally validates the local CSV hashes when they are present.
- `make report` regenerates [`reports/claimlens-report.md`](reports/claimlens-report.md) and [`reports/claimlens-report.html`](reports/claimlens-report.html) from the saved artifacts.

The three supplied CSV inputs (`answers.csv`, `brand_facts.csv`, `development_gold.csv`) are kept local and are not committed; their exact SHA-256 hashes are recorded in [`evidence/MANIFEST.json`](evidence/MANIFEST.json).

## Results

All headline numbers below come from the four canonical artifacts and are reproduced by `make verify` and `make report`; the complete generated report is [`reports/claimlens-report.md`](reports/claimlens-report.md) ([HTML](reports/claimlens-report.html)).

### Metric definitions

For a labeled split with `G` gold claims, `P` accepted predictions, `M` exact span matches, and `C` matches whose label is correct:

- Extraction precision `M/P`, recall `M/G`, F1 `2M/(P+G)`.
- Joint precision `C/P`, recall `C/G`, F1 `2C/(P+G)`.
- Coverage `C/G` (identical to joint recall).
- Macro label F1: unweighted mean of per-label F1 over `supported`, `contradicted`, and `unknown`; zero for a zero denominator.
- Matching requires the same answer ID, exact start/end offsets, and exact quote. An answer error emits no predictions and leaves every gold claim for that answer in `G` as a miss; errors are never relabeled as `unknown`.
- Check-split quality fields are `null` because the held-out labels are not in this repository.

### Development: official end-to-end metrics (all 40 answers)

Source: `artifacts/v1-development-corrected-final/report.json` and `artifacts/v2-development-corrected-final/report.json`.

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

The observed joint-F1 delta is `+0.049480`. The paired bootstrap over the 40 scheduled answers (resampling answers with replacement and recomputing aggregate micro joint F1; 2,000 resamples, seed `0`) gives point estimate `+0.049480` and 95% CI `[-0.078667, +0.176501]`. The interval includes zero, so the development gain is descriptive, not statistically conclusive. See [`docs/metrics-audit.md`](docs/metrics-audit.md) for the bootstrap-definition fix and the retained pre-fix comparison.

### Per-label development F1

| Label | v1 F1 | v2 F1 | Delta |
|---|---:|---:|---:|
| supported | 0.677419 | 0.708333 | +0.030914 |
| contradicted | 0.655914 | 0.703518 | +0.047604 |
| unknown | 0.663415 | 0.731481 | +0.068067 |

### Completion and failure analysis

| Run | Scheduled | OK | Errors | Error types | Predictions |
|---|---:|---:|---:|---|---:|
| v1 development | 40 | 22 | 18 | 18 `provider_timeout` | 201 |
| v2 development | 40 | 26 | 14 | 13 `provider_timeout`, 1 `invalid_output` | 231 |
| v1 check | 10 | 5 | 5 | 5 `provider_timeout` | 44 |
| v2 check | 10 | 9 | 1 | 1 `provider_timeout` | 83 |

Every terminal timeout occurred on turn 2 after the first attempt and the single retry both timed out. Turn-1 timeouts were recovered by the retry. The cause of the timeouts is not proven. During this audit the provider adapter was fixed to disable hidden SDK retries (`max_retries=0`) so future runs follow the explicit one-retry-per-turn policy; HTTP 5xx classification was aligned with the adapter, deterministic timeout/retry tests were added, and `claimlens.tracing` no longer loads `.env` on import. Saved artifacts were not modified. Full attempt diagnostics and exact repeat commands are in [`docs/failure-analysis.md`](docs/failure-analysis.md).

### Exploratory: completed answers only

These are **not** the official protocol; they condition on post-outcome completion and the completed subsets differ by version.

| Run | Completed | G | P | Extraction P/R/F1 | Joint P/R/F1 | Coverage | Macro F1 |
|---|---:|---:|---:|---|---|---:|---:|
| v1 development | 22/40 | 201 | 201 | 1.0000 / 1.0000 / 1.0000 | 0.9552 / 0.9552 / 0.9552 | 0.9552 | 0.9549 |
| v2 development | 26/40 | 239 | 231 | 1.0000 / 0.9665 / 0.9830 | 0.9394 / 0.9079 / 0.9234 | 0.9079 | 0.9229 |

On the 18 answers completed by both versions (G = 163, P = 163 per run), joint F1 is `0.950920` for v1 and `0.957055` for v2 (delta `+0.006135`). Most of the official headline gain coincides with the different completion sets (22/40 vs 26/40), not with a large quality change on shared completed answers. The single saved run per version cannot separate prompt effect from provider completion variance; a controlled multi-repeat live run with the same protocol is still needed.

### Check split (labels held out)

| Run | OK / scheduled | Errors | Predictions | Quality |
|---|---:|---:|---:|---|
| v1 check | 5/10 | 5 `provider_timeout` | 44 | `null` (labels unavailable) |
| v2 check | 9/10 | 1 `provider_timeout` | 83 | `null` (labels unavailable) |

The check split is too small for a meaningful generalization claim, and no quality score is reported because the labels are held out.

### Limitations

- Only 40 development and 10 check answers; the bootstrap interval includes zero.
- One saved live run per version/split; run-to-run variance was not measured.
- Completion differs between versions; the shared-completed subset shows only a tiny difference.
- Timeout cause is unproven; the 15-second request limit and retry budget were kept fixed for the saved runs.
- The prompt change is confounded with shared deterministic validation/filtering changes relative to earlier historical frozen runs; both canonical corrected runs share one source revision and differ by prompt version.
- Langfuse evidence is sanitized metadata and remote confirmation counts; full remote payload exports were not retained.
- The service is a local thin API: no production authentication, rate limiting, or durable recovery is implemented; see Security below.

## API and PostgreSQL

The API is intentionally thin: routes validate HTTP input, call an injected/configured agent or split runner, and persist run/answer/claim rows in PostgreSQL.

```bash
createdb claimlens
cp .env.example .env   # set OPENROUTER_API_KEY (OpenRouter is the default), DATABASE_URL, optional Langfuse keys
set -a; . ./.env; set +a
make run               # uvicorn claimlens.api.app:app on 127.0.0.1:8000
```

The default `.env.example` is configured for OpenRouter's OpenAI-compatible endpoint (`OPENROUTER_MODEL=openai/gpt-5-mini`, `OPENROUTER_BASE_URL=https://openrouter.ai/api/v1`). The provider adapter also accepts the legacy direct OpenAI variables (`OPENAI_API_KEY`, `OPENAI_MODEL`, optional `OPENAI_BASE_URL`); new run metadata records the actual provider name, model, and base URL. The four canonical artifacts remain the original direct-OpenAI runs.

Endpoints:

```bash
# Classify one answer (validated claims returned)
curl -sS -X POST http://127.0.0.1:8000/classify \
  -H 'content-type: application/json' \
  -d '{"answer_id":"C01","brand_id":"cleartrail","question":"Which speaker?","ai_answer":"The Mini costs INR 1,299 in India.","agent_version":"v1"}'

# Start a fixed-split run (requires DATABASE_URL and provider credentials)
curl -sS -X POST http://127.0.0.1:8000/evaluation-runs \
  -H 'content-type: application/json' \
  -d '{"agent_version":"v2","split":"development"}'

# Retrieve persisted run, answer outcomes, and claim rows
curl -sS http://127.0.0.1:8000/evaluation-runs/<uuid>
```

Behavior:

- `POST /classify`: returns 200 with validated claims; invalid requests or extra gold/claim-list fields return 422; unknown brand returns 404; provider/invalid-output failure returns 502; timeout returns 504. Error envelopes are sanitized type/message pairs and never echo provider details or credentials.
- `POST /evaluation-runs`: requires `agent_version` in `v1|v2` and `split` in `development|check`; returns 201 with `run_id`, status, counts, and metrics (quality `null` for check).
- `GET /evaluation-runs/{id}`: returns the joined run metadata, `answer_results`, and `claim_results` in stable answer/span order; invalid UUID returns 422, missing run returns 404.
- PostgreSQL schema: `runs`, `answer_results` (unique `(run_id, answer_id)`), and `claim_results` (foreign keys to the answer row, unique span per run/answer). All queries are parameterized.
- Input validation rejects unknown fields; gold labels and gold/claim-list fields are never accepted from the HTTP boundary.
- **Security posture:** this is a local developer service (bound to `127.0.0.1` by `make run`). There is no authentication layer or request rate limiter by design; expose it only behind an authenticated gateway if needed. Credentials come only from environment variables, `.env` is ignored, tracing no longer auto-loads `.env` on import, and errors are sanitized. Artifact output labels are restricted to safe single-directory names and resolved strictly inside the artifact root.

## Docker

```bash
docker build --tag claimlens:local .
docker run --rm --env-file .env -p 8000:8000 claimlens:local
```

The image uses `python:3.12.7-slim` and installs `requirements.lock`. CI builds the image on every push and pull request.

## Reproducing results and live runs

Offline verification of the saved results:

```bash
make lint
make test
make verify
make report
PYTHONPATH=. .venv/bin/python evidence/audit/repository_audit.py
```

Live reruns require the local CSV inputs in the repository root (or `CLAIMLENS_DATA_DIR`) and sourced credentials. Run the readiness check first (it validates CSV hashes and the configured OpenRouter/OpenAI credential without model inference), then launch new artifact directories; canonical runs are never overwritten:

```bash
set -a; . ./.env; set +a
make doctor

# optional one-answer latency/token probe (uses model inference):
.venv/bin/python -m claimlens.tools.preflight --probe A02 --probe-version v2

.venv/bin/python -m runner.experiment \
  --agent-version v1 --split development \
  --artifact-label v1-development-repeat1
.venv/bin/python -m runner.experiment \
  --agent-version v2 --split development \
  --artifact-label v2-development-repeat1
```

Set `DATABASE_URL` to a PostgreSQL database and run the integration suite:

```bash
DATABASE_URL=postgresql://claimlens:claimlens@localhost:5432/claimlens \
  .venv/bin/pytest -q tests/integration/test_api_postgres.py tests/api
```

## Evidence map

| Area | Where to look |
|---|---|
| Canonical artifacts and directory hashes | [`artifacts/README.md`](artifacts/README.md); four `artifacts/*-corrected-final/` directories |
| Superseded/diagnostic run evidence | [`artifacts/superseded/`](artifacts/README.md) |
| Generated static report | [`reports/claimlens-report.md`](reports/claimlens-report.md), [`reports/claimlens-report.html`](reports/claimlens-report.html) |
| Metric definitions, bootstrap audit, completed-only analysis | [`docs/metrics-audit.md`](docs/metrics-audit.md) |
| Timeout/retry diagnosis and code fixes | [`docs/failure-analysis.md`](docs/failure-analysis.md) |
| Data/model/run provenance | [`docs/history.md`](docs/history.md) |
| Manifest and hashes | [`evidence/MANIFEST.json`](evidence/MANIFEST.json) |
| Canonical run summary / comparison | [`evidence/final-run-summary.json`](evidence/final-run-summary.json), [`evidence/v1-v2-final-comparison.json`](evidence/v1-v2-final-comparison.json) |
| Langfuse sanitized evidence | [`evidence/langfuse/langfuse-evidence.md`](evidence/langfuse/langfuse-evidence.md) |
| Repository audit and test receipts | [`evidence/audit/current-audit.json`](evidence/audit/current-audit.json), [`evidence/pytest-output.txt`](evidence/pytest-output.txt), [`evidence/verify-output.txt`](evidence/verify-output.txt) |
| Tests | [`tests/`](tests) (`make test`) |

# Failure and timeout analysis

## Observed failure counts

From the canonical outcome files and exchange logs:

| Run | OK / scheduled | Error types | Terminal timeout attempts |
|---|---:|---|---|
| v1 development | 22/40 | 18 provider_timeout | all turn 2, attempt 2; 18 total |
| v2 development | 26/40 | 13 provider_timeout, 1 invalid_output | all turn 2, attempt 2; 13 total |
| v1 check | 5/10 | 5 provider_timeout | all turn 2, attempt 2; 5 total |
| v2 check | 9/10 | 1 provider_timeout | turn 2, attempt 2; 1 total |

The single v2 development `invalid_output` is A09: the provider returned a
response on turn 2, but the model payload failed strict claim-field
validation (`claim fields are incomplete or unknown`). No claim was accepted.

Attempt-level diagnostics from the sanitized exchange files:

- v1 development: turn 1 attempt 1 timeouts = 8 (all recovered on attempt 2);
  turn 2 attempt 1 timeouts = 22; turn 2 attempt 2 timeouts = 18.
- v2 development: turn 1 attempt 1 timeouts = 5 (all recovered on attempt 2);
  turn 2 attempt 1 timeouts = 21; turn 2 attempt 2 timeouts = 13.
- v1 check: turn 2 attempt 1 timeouts = 7; turn 2 attempt 2 timeouts = 5.
- v2 check: turn 2 attempt 1 timeouts = 2; turn 2 attempt 2 timeouts = 1.

All saved runs used the protocol settings: `gpt-5-mini-2025-08-07`, minimal
reasoning effort, 2000 completion tokens, 15-second timeout per provider
request, at most two attempts per turn, three model turns, global provider
concurrency 3, and serialized post-tool completion turns.

## Diagnosis

The request flow is:

1. `AsyncExecutor` starts all answer agents; a process-wide semaphore limits
   active provider requests to 3.
2. Turn 1 returns `get_brand_facts` tool calls; the fact payload is attached
   to messages.
3. Post-tool completion turns are serialized through a single semaphore. Each
   completion attempt has a 15-second timeout; a timeout is retried once with
   the same 15-second budget.
4. A second timeout becomes a terminal `provider_timeout` outcome, with no
   accepted predictions; its gold claims remain missed in the official score.

The exchange logs show the dominant failure is turn-2 completion timing out
after the full catalogue fact payload has been added to the request. The
serialized queue explains the long end-to-end `latency_ms` values (the
`latency_ms` field is elapsed wall-clock time since batch start, including
queue time, not isolated provider latency). The saved artifacts cannot prove
whether the underlying cause was provider latency, account tier, or payload
size; only one live run per version was saved and the 15-second limit and
retry policy were kept fixed.

## Code-path fixes for future runs

These changes do not mutate any saved artifact or rerun a model:

1. **Hidden SDK retries disabled.** `OpenAIProvider` now creates the
   `AsyncOpenAI` client with `max_retries=0`. The SDK default allowed hidden
   HTTP retries inside one explicit attempt, which could multiply requests
   beyond the documented "at most one retry per turn" policy and consume the
   timeout budget with SDK backoff. The agent/executor now own the retry layer.
2. **Consistent transient classification.** The agent's retry predicate now
   treats HTTP 5xx responses as transient alongside 429, matching the provider
   adapter mapping. Authentication failures and malformed output remain
   non-retryable.
3. **No implicit credential loading on import.** `claimlens.tracing` no
   longer calls `load_dotenv()` at import time. Live commands source `.env`
   explicitly (`set -a; . ./.env; set +a`) or use Docker `--env-file`, so
   tests and imports cannot silently pick up local credentials.
4. **Artifact path safety.** `runner.experiment` validates
   `artifact_label` and resolves the output directory strictly inside the
   artifact root, rejecting `..`, path separators, absolute paths, and hidden
   path tricks.
5. **Deterministic retry/timeout tests.** Fake-provider tests cover one
   retry then success, terminal timeout after two attempts, 429 retry,
   non-retryable auth/malformed output, 5xx retryability, executor timeout
   isolation, and the client's zero hidden-retry setting.
6. **Preflight and per-attempt telemetry.** `make doctor` validates local CSV
   hashes and the configured OpenRouter or OpenAI credential without inference
   (and can optionally probe one answer for latency/token usage). Future runs
   record per-attempt `duration_ms`, prompt/completion/total tokens, and
   reasoning tokens in sanitized exchange logs so any remaining timeout can be
   attributed to generation latency versus queueing.
7. **OpenRouter configuration.** `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`
   (default `openai/gpt-5-mini`), and `OPENROUTER_BASE_URL` select OpenRouter's
   OpenAI-compatible endpoint; direct `OPENAI_*` variables remain supported.
   Run metadata records the resolved `provider`, `model`, and `base_url` so a
   gateway run cannot be mistaken for a direct-provider artifact. OpenRouter
   is a separate provider path; its artifacts must be stored in new
   directories and disclosed as such.

## What remains unknown

The cause of the corrected runs' lower completion rate (22/40 and 26/40
versus 37/40 in earlier frozen runs) is not proven. Run-to-run variance was
not measured because only one canonical run per version is retained. The
completed-only analysis in `docs/metrics-audit.md` shows the headline gain is
sensitive to which answers completed.

## Exact controlled rerun commands (requires credentials and budget)

No live rerun was run during this audit. To measure variance, source the local
environment and run repeat artifacts into new labels (never overwrite the
canonical artifacts):

```bash
set -a; . ./.env; set +a
make doctor
.venv/bin/python -m runner.experiment \
  --agent-version v1 --split development \
  --artifact-label v1-development-repeat1
.venv/bin/python -m runner.experiment \
  --agent-version v2 --split development \
  --artifact-label v2-development-repeat1
```

The CLI validates the label, writes a new directory, and records the same
settings/manifest hashes. Keep the 15-second request limit and the one-retry
policy fixed for comparability. `--no-verify-traces` exists only for local
controlled experiments when Langfuse credentials are intentionally absent.

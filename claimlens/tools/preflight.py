"""Preflight checks and single-answer latency probe for live ClaimLens runs.

This command never writes artifacts.  ``make doctor`` verifies local CSV
hashes and validates the configured OpenRouter (or direct OpenAI) credential
without model inference; the optional ``--probe`` flag runs one answer through
the real agent and reports per-attempt latency and token usage for diagnosing
timeouts.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv
from openai import AuthenticationError, OpenAI

from agent.core import ClaimAgent, _usage_tokens
from claimlens.contracts import AgentInput
from claimlens.loaders import CsvFactStore, load_answers, sha256_file
from claimlens.tracing import NoOpTracer
from providers.openai import OpenAIProvider, resolve_provider_config


ROOT = Path(__file__).resolve().parents[2]
REQUIRED_CSVS = ("answers.csv", "brand_facts.csv", "development_gold.csv")


def _safe_message(exc: BaseException) -> str:
    text = str(exc).replace("\n", " ").replace("\r", " ")
    text = re.sub(
        r"(?i)(bearer|api[_-]?key|secret(?:_key)?|token)\s*[:=]\s*[^\s,;]+",
        r"\1=<redacted>",
        text,
    )
    return text[:300]


def _error_code(exc: BaseException) -> str | None:
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        error = body.get("error", body)
        if isinstance(error, dict) and isinstance(error.get("code"), str):
            return error["code"]
    code = getattr(exc, "code", None)
    return code if isinstance(code, str) else None


def check_inputs(root: Path = ROOT) -> dict[str, Any]:
    manifest_path = root / "evidence" / "MANIFEST.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"status": "failed", "reason": f"cannot read manifest: {type(exc).__name__}"}
    expected = manifest.get("csv_sha256", {}) if isinstance(manifest, dict) else {}
    missing: list[str] = []
    mismatched: list[str] = []
    for name in REQUIRED_CSVS:
        path = root / name
        if not path.is_file():
            missing.append(name)
            continue
        if isinstance(expected.get(name), str) and sha256_file(path) != expected[name]:
            mismatched.append(name)
    status = "ok" if not missing and not mismatched else "failed"
    return {"status": status, "missing": missing, "hash_mismatches": mismatched}


def _check_openrouter_auth(api_key: str, base_url: str, *, timeout: float) -> dict[str, Any] | None:
    """Validate an OpenRouter key via its authenticated ``/key`` endpoint.

    OpenRouter's ``/models`` endpoint is public, so listing models alone does
    not prove that an API key is valid.
    """

    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}/key",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout,
        )
    except Exception as exc:
        return {
            "status": "error",
            "error_type": type(exc).__name__,
            "message": _safe_message(exc),
        }
    if response.status_code in {401, 403}:
        try:
            payload = response.json()
            error = payload.get("error", payload) if isinstance(payload, dict) else {}
            error_code = error.get("code") if isinstance(error, dict) else None
        except ValueError:
            error_code = None
        return {
            "status": "failed",
            "error_type": "AuthenticationError",
            "error_code": error_code,
            "http_status": response.status_code,
            "message": "LLM credentials were rejected",
        }
    if response.status_code >= 400:
        return {
            "status": "error",
            "error_type": "HTTPStatusError",
            "http_status": response.status_code,
            "message": "LLM key validation endpoint failed",
        }
    return None


def check_provider(*, timeout: float = 12.0) -> dict[str, Any]:
    config = resolve_provider_config()
    api_key = config["api_key"] or ""
    model = config["model"] or ""
    base_url = config["base_url"]
    provider_name = config["provider_name"] or "openai"
    if not api_key or not model:
        return {
            "status": "failed",
            "reason": "OPENROUTER_API_KEY (or OPENAI_API_KEY) and a model must be set",
            "provider_name": provider_name,
            "base_url": base_url,
        }
    if provider_name == "openrouter" or (base_url and "openrouter.ai" in base_url):
        failure = _check_openrouter_auth(api_key, base_url or "", timeout=timeout)
        if failure is not None:
            return {
                **failure,
                "provider_name": provider_name,
                "model": model,
                "base_url": base_url,
            }
    client_kwargs: dict[str, Any] = {
        "api_key": api_key,
        "timeout": timeout,
        "max_retries": 0,
    }
    if base_url:
        client_kwargs["base_url"] = base_url
    client = OpenAI(**client_kwargs)
    try:
        models = client.models.list()
    except AuthenticationError as exc:
        return {
            "status": "failed",
            "provider_name": provider_name,
            "model": model,
            "base_url": base_url,
            "error_type": type(exc).__name__,
            "error_code": _error_code(exc),
            "http_status": getattr(exc, "status_code", None),
            "message": "LLM credentials were rejected",
        }
    except Exception as exc:
        return {
            "status": "error",
            "provider_name": provider_name,
            "model": model,
            "base_url": base_url,
            "error_type": type(exc).__name__,
            "message": _safe_message(exc),
        }
    model_ids = [getattr(item, "id", None) for item in getattr(models, "data", [])]
    # OpenRouter returns "vendor/model" slugs; direct OpenAI uses bare IDs.
    available = model in model_ids
    return {
        "status": "ok" if available else "failed",
        "provider_name": provider_name,
        "model": model,
        "base_url": base_url,
        "model_available": available,
        "reachable_models": len(model_ids),
    }


check_openai = check_provider


def check_langfuse() -> dict[str, Any]:
    configured = bool(
        os.getenv("LANGFUSE_PUBLIC_KEY")
        and os.getenv("LANGFUSE_SECRET_KEY")
        and (os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST"))
    )
    return {"status": "configured" if configured else "not_configured"}


class _TimedProvider:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.calls: list[dict[str, Any]] = []

    @property
    def settings(self) -> dict[str, Any]:
        return dict(getattr(self.inner, "settings", {}))

    @property
    def model(self) -> Any:
        return getattr(self.inner, "model", None)

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Any:
        started = time.perf_counter()
        try:
            response = await self.inner.complete(messages, tools)
        except Exception as exc:
            self.calls.append(
                {
                    "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                    "error_type": type(exc).__name__,
                }
            )
            raise
        self.calls.append(
            {
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                **_usage_tokens(response),
            }
        )
        return response


async def probe_answer(
    answer_id: str,
    *,
    agent_version: str = "v2",
    request_timeout: float = 15.0,
    root: Path = ROOT,
) -> dict[str, Any]:
    answers = {answer.answer_id: answer for answer in load_answers(root / "answers.csv", split="development")}
    if answer_id not in answers:
        raise ValueError(f"answer_id not in development split: {answer_id}")
    answer = answers[answer_id]
    provider = _TimedProvider(OpenAIProvider(request_timeout=request_timeout))
    agent = ClaimAgent(
        provider,
        CsvFactStore.from_csv(root / "brand_facts.csv"),
        NoOpTracer(),
        agent_version=agent_version,
        request_timeout=request_timeout,
        retry_delay=0,
    )
    started = time.perf_counter()
    outcome = await agent.run(
        AgentInput(
            answer_id=answer.answer_id,
            brand_id=answer.brand_id,
            question=answer.question,
            ai_answer=answer.ai_answer,
        )
    )
    return {
        "answer_id": answer_id,
        "agent_version": agent_version,
        "request_timeout_seconds": request_timeout,
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
        "status": outcome.status,
        "error_type": outcome.error_type,
        "claims": len(outcome.claims),
        "attempts": provider.calls,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check ClaimLens live-run readiness.")
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--no-network", action="store_true", help="Skip the OpenAI credential check.")
    parser.add_argument("--probe", default=None, metavar="ANSWER_ID", help="Run one development answer.")
    parser.add_argument("--probe-version", choices=("v1", "v2"), default="v2")
    parser.add_argument("--probe-timeout", type=float, default=15.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    load_dotenv(args.root / ".env", override=False)
    report: dict[str, Any] = {
        "inputs": check_inputs(args.root),
        "langfuse": check_langfuse(),
    }
    if not args.no_network:
        report["provider"] = check_provider()
    if args.probe:
        if report["inputs"]["status"] != "ok":
            report["probe"] = {"status": "skipped", "reason": "local CSV inputs unavailable"}
        else:
            try:
                report["probe"] = asyncio.run(
                    probe_answer(
                        args.probe,
                        agent_version=args.probe_version,
                        request_timeout=args.probe_timeout,
                        root=args.root,
                    )
                )
            except Exception as exc:
                report["probe"] = {"status": "error", "message": _safe_message(exc)}
    failures = [
        key
        for key in ("inputs", "provider")
        if key in report and report[key]["status"] not in {"ok"}
    ]
    if args.probe and report.get("probe", {}).get("status") != "ok":
        failures.append("probe")
    report["status"] = "ok" if not failures else "failed"
    report["failures"] = failures
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["check_inputs", "check_langfuse", "check_openai", "check_provider", "main", "probe_answer"]

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from claimlens.api import create_app
from claimlens.contracts import ProviderTimeoutError, ProviderTransientError
from claimlens.db import PostgresRunRepository
from claimlens.tracing import NoOpTracer
from runner.executor import AsyncExecutor
from runner.experiment import run_split


def _database_url() -> str:
    value = os.getenv("DATABASE_URL")
    if not value:
        pytest.skip("DATABASE_URL is not configured")
    return value


@pytest.fixture()
def repository() -> PostgresRunRepository:
    try:
        value = PostgresRunRepository(_database_url())
        value.ensure_schema()
    except Exception as exc:  # pragma: no cover - depends on local services
        pytest.skip(f"PostgreSQL unavailable: {exc}")
    return value


class _Agent:
    async def classify(self, input_data: Any, agent_version: str) -> dict[str, Any]:
        if input_data.brand_id == "secret-brand":
            raise ProviderTransientError("provider key should never be returned")
        return {"answer_id": input_data.answer_id, "claims": []}


class _Runner:
    def __init__(self, report_path: Path) -> None:
        self.report_path = report_path

    async def run_split(
        self, agent_version: str, split: str, repository: PostgresRunRepository
    ) -> dict[str, Any]:
        run_id = repository.create_run(
            {
                "split": split,
                "agent_version": agent_version,
                "status": "running",
            }
        )
        claim = {
            "claim_id": "A01:0:4",
            "start_char": 0,
            "end_char": 4,
            "quote": "Fact",
            "label": "supported",
            "fact_ids": [],
            "reason": "catalogue",
        }
        return {
            "run_id": run_id,
            "status": "completed",
            "counts": {"scheduled": 3, "answers": 3, "ok": 2, "errors": 1, "predictions": 1},
            "metrics": {"joint_f1": 0.5} if split == "development" else {"joint_f1": None},
            "report_path": str(self.report_path),
            # Deliberately leave the outcomes unsorted.  The API and repository
            # must retain all rows and make retrieval deterministic.
            "scheduled_answer_ids": ["A03", "A01", "A02"],
            "answer_outcomes": [
                {
                    "answer_id": "A02",
                    "status": "ok",
                    "latency_ms": 2,
                    "claims": [],
                },
                {
                    "answer_id": "A03",
                    "status": "error",
                    "latency_ms": 3,
                    "error_type": "provider_failure",
                    "error_message": "provider secret must not be exposed",
                    "claims": [],
                },
                {"answer_id": "A01", "status": "ok", "latency_ms": 1, "claims": [claim]},
            ],
        }


def test_all_endpoints_use_real_postgres_and_post_get_agree(
    repository: PostgresRunRepository, tmp_path: Path,
) -> None:
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            {
                "predictions": [
                    {
                        "answer_id": "A01",
                        "claim_id": "A01:0:4",
                        "start_char": 0,
                        "end_char": 4,
                        "quote": "Fact",
                        "label": "supported",
                        "fact_ids": [],
                        "reason": "catalogue",
                    }
                ],
                "matches": [
                    {
                        "answer_id": "A01",
                        "prediction_claim_id": "A01:0:4",
                        "gold_claim_id": "gold-A01",
                        "expected_label": "supported",
                        "label_correct": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    client = TestClient(
        create_app(agent=_Agent(), runner=_Runner(report), repository=repository)
    )

    classify = client.post(
        "/classify",
        json={
            "answer_id": "C01",
            "brand_id": "known",
            "question": "Which facts?",
            "ai_answer": "No extracted claims.",
            "agent_version": "v1",
        },
    )
    assert classify.status_code == 200
    assert classify.json() == {"answer_id": "C01", "claims": []}

    invalid = client.post(
        "/classify",
        json={
            "answer_id": "C01",
            "brand_id": "known",
            "question": "Which facts?",
            "ai_answer": "No extracted claims.",
            "agent_version": "v1",
            "gold_claims": [],
        },
    )
    assert invalid.status_code == 422
    assert invalid.json() == {"type": "validation_error", "message": "invalid request"}

    sanitized = client.post(
        "/classify",
        json={
            "answer_id": "C01",
            "brand_id": "secret-brand",
            "question": "Which facts?",
            "ai_answer": "No extracted claims.",
            "agent_version": "v1",
        },
    )
    assert sanitized.status_code == 502
    assert "provider key" not in sanitized.text

    created = client.post(
        "/evaluation-runs",
        json={"agent_version": "v1", "split": "development"},
    )
    assert created.status_code == 201
    posted = created.json()
    run_id = posted["run_id"]

    persisted = repository.get_run(run_id)
    assert persisted is not None
    assert posted["counts"] == persisted["counts"]
    assert posted["metrics"] == persisted["metrics"]
    assert [row["answer_id"] for row in persisted["answer_results"]] == [
        "A01",
        "A02",
        "A03",
    ]
    assert persisted["answer_results"][0]["claims"][0]["gold_claim_id"] == "gold-A01"
    assert persisted["answer_results"][0]["claims"][0]["label_correct"] is True
    assert persisted["answer_results"][1]["claims"] == []
    assert persisted["answer_results"][2]["status"] == "error"
    assert "provider secret" not in str(persisted["answer_results"][2])

    retrieved = client.get(f"/evaluation-runs/{run_id}")
    assert retrieved.status_code == 200
    body = retrieved.json()
    assert body["run_id"] == run_id
    assert [row["answer_id"] for row in body["answer_results"]] == ["A01", "A02", "A03"]
    assert [row["claim_id"] for row in body["claim_results"]] == ["A01:0:4"]
    assert body["counts"] == posted["counts"]
    assert body["metrics"] == posted["metrics"]

    assert client.get("/evaluation-runs/not-a-uuid").json() == {
        "type": "validation_error",
        "message": "invalid request",
    }
    assert client.get("/evaluation-runs/not-a-uuid").status_code == 422


def _write_e2e_dataset(directory: Path) -> str:
    text = "Test Brand Mini has a 5 hour battery."
    with (directory / "answers.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["answer_id", "split", "brand_id", "question", "ai_answer"])
        writer.writerow(["A01", "development", "testbrand", "What is the battery?", text])
        writer.writerow(["A02", "development", "testbrand", "What is the battery?", text])
    with (directory / "brand_facts.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "fact_id",
                "brand_id",
                "model_id",
                "field",
                "value",
                "value_type",
                "unit",
                "condition",
                "valid_from",
                "valid_to",
            ]
        )
        writer.writerow(
            [
                "testbrand.mini.battery",
                "testbrand",
                "mini",
                "battery_hours",
                "5",
                "number",
                "hours",
                "",
                "",
                "",
            ]
        )
    with (directory / "development_gold.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "answer_id",
                "claim_id",
                "start_char",
                "end_char",
                "quote",
                "expected_label",
                "evidence_fact_ids",
                "explanation",
                "difficulty_tags",
            ]
        )
        for answer_id in ("A01", "A02"):
            writer.writerow(
                [
                    answer_id,
                    f"{answer_id}:0:{len(text)}",
                    "0",
                    str(len(text)),
                    text,
                    "supported",
                    "testbrand.mini.battery",
                    "The catalogue states 5 hours of battery.",
                    "easy",
                ]
            )
    return text


class _StubProvider:
    """Deterministic provider that exercises tool use, retry, and timeout."""

    settings = {"provider": "stub", "model": "stub-model"}

    def __init__(self, text: str) -> None:
        self.text = text
        self.calls: dict[str, int] = {}
        self.script: dict[str, list[str]] = {
            "C01": ["tool", "final"],
            "A01": ["transient", "tool", "final"],
            "A02": ["timeout", "timeout"],
        }

    @staticmethod
    def _with_usage(payload: dict[str, Any]) -> dict[str, Any]:
        payload["usage"] = {
            "prompt_tokens": 11,
            "completion_tokens": 7,
            "total_tokens": 18,
            "completion_tokens_details": {"reasoning_tokens": 2},
        }
        return payload

    async def complete(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> Any:
        answer_id = messages[1]["content"].splitlines()[0].split(": ", 1)[1]
        index = self.calls.get(answer_id, 0)
        self.calls[answer_id] = index + 1
        action = self.script[answer_id][index]
        if action == "transient":
            raise ProviderTransientError("simulated transient failure")
        if action == "timeout":
            raise ProviderTimeoutError("simulated timeout")
        if action == "tool":
            return self._with_usage({
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "get_brand_facts",
                                        "arguments": json.dumps({"brand_id": "testbrand"}),
                                    },
                                }
                            ],
                        }
                    }
                ]
            })
        claim = {
            "claim_id": f"{answer_id}:0:{len(self.text)}",
            "start_char": 0,
            "end_char": len(self.text),
            "quote": self.text,
            "label": "supported",
            "fact_ids": ["testbrand.mini.battery"],
            "reason": "The catalogue states 5 hours of battery.",
        }
        return self._with_usage({
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"answer_id": answer_id, "claims": [claim]}),
                        "tool_calls": [],
                    }
                }
            ]
        })


class _RealRunnerWithStubProvider:
    def __init__(self, provider: _StubProvider, data_dir: Path, artifact_dir: Path) -> None:
        self.provider = provider
        self.data_dir = data_dir
        self.artifact_dir = artifact_dir

    async def run_split(
        self, agent_version: str, split: str, repository: PostgresRunRepository
    ) -> dict[str, Any]:
        return await run_split(
            agent_version,
            split,
            repository=repository,
            data_dir=self.data_dir,
            artifact_dir=self.artifact_dir,
            artifact_label="e2e-run",
            tracer=NoOpTracer(),
            provider=self.provider,
            verify_traces=False,
        )


def test_configured_end_to_end_classify_and_run_with_fake_provider_and_postgres(
    repository: PostgresRunRepository, tmp_path: Path
) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    text = _write_e2e_dataset(data_dir)
    artifact_dir = tmp_path / "artifacts"
    provider = _StubProvider(text)
    executor = AsyncExecutor(provider, _csv_store(data_dir), agent_version="v1", retry_delay=0)
    client = TestClient(
        create_app(
            agent={"v1": executor, "v2": executor},
            runner=_RealRunnerWithStubProvider(provider, data_dir, artifact_dir),
            repository=repository,
        )
    )

    classified = client.post(
        "/classify",
        json={
            "answer_id": "C01",
            "brand_id": "testbrand",
            "question": "What is the battery?",
            "ai_answer": text,
            "agent_version": "v1",
        },
    )
    assert classified.status_code == 200
    assert classified.json()["claims"][0]["quote"] == text
    assert classified.json()["claims"][0]["fact_ids"] == ["testbrand.mini.battery"]
    assert provider.calls["C01"] == 2

    created = client.post(
        "/evaluation-runs",
        json={"agent_version": "v1", "split": "development"},
    )
    assert created.status_code == 201
    payload = created.json()
    assert payload["counts"] == {
        "scheduled": 2,
        "answers": 2,
        "ok": 1,
        "errors": 1,
        "predictions": 1,
    }
    assert payload["metrics"]["answer_errors"] == 1
    assert payload["metrics"]["gold_claims"] == 2
    assert payload["metrics"]["predictions"] == 1
    assert payload["metrics"]["joint_f1"] == pytest.approx(2 / 3)
    assert provider.calls["A01"] == 3
    assert provider.calls["A02"] == 2

    retrieved = client.get(f"/evaluation-runs/{payload['run_id']}")
    assert retrieved.status_code == 200
    body = retrieved.json()
    assert [row["answer_id"] for row in body["answer_results"]] == ["A01", "A02"]
    assert body["answer_results"][0]["status"] == "ok"
    assert body["answer_results"][0]["claims"][0]["gold_claim_id"] == f"A01:0:{len(text)}"
    assert body["answer_results"][0]["claims"][0]["label_correct"] is True
    assert body["answer_results"][1]["status"] == "error"
    assert body["answer_results"][1]["error_type"] == "provider_timeout"
    assert body["answer_results"][1]["claims"] == []
    assert body["metrics"] == payload["metrics"]

    exchanges = [
        json.loads(line)
        for line in (artifact_dir / "e2e-run" / "exchanges.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    successes = [
        event
        for event in exchanges
        if event.get("kind") == "provider_attempt" and event.get("phase") == "success"
    ]
    assert successes
    assert all(isinstance(event.get("duration_ms"), (int, float)) for event in successes)
    assert successes[0]["prompt_tokens"] == 11
    assert successes[0]["completion_tokens"] == 7
    assert successes[0]["reasoning_tokens"] == 2
    timeouts = [
        event
        for event in exchanges
        if event.get("kind") == "provider_attempt"
        and event.get("phase") == "error"
        and event.get("error_type") == "ProviderTimeoutError"
    ]
    assert len(timeouts) == 2
    assert all(isinstance(event.get("duration_ms"), (int, float)) for event in timeouts)


def _csv_store(data_dir: Path):
    from claimlens.loaders import CsvFactStore

    return CsvFactStore.from_csv(data_dir / "brand_facts.csv")

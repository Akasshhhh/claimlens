from __future__ import annotations

import json
from types import SimpleNamespace
from pathlib import Path

import pytest

from claimlens.tools import preflight


def test_check_inputs_matches_manifest_and_reports_missing_and_mismatched(tmp_path: Path) -> None:
    (tmp_path / "evidence").mkdir()
    for name in preflight.REQUIRED_CSVS:
        (tmp_path / name).write_text("id\n", encoding="utf-8")
    hashes = {
        name: preflight.sha256_file(tmp_path / name) for name in preflight.REQUIRED_CSVS
    }
    manifest = tmp_path / "evidence" / "MANIFEST.json"
    manifest.write_text(json.dumps({"csv_sha256": hashes}), encoding="utf-8")

    assert preflight.check_inputs(tmp_path)["status"] == "ok"

    (tmp_path / "answers.csv").write_text("changed\n", encoding="utf-8")
    (tmp_path / "brand_facts.csv").unlink()
    broken = preflight.check_inputs(tmp_path)
    assert broken["status"] == "failed"
    assert broken["hash_mismatches"] == ["answers.csv"]
    assert broken["missing"] == ["brand_facts.csv"]


def test_check_openai_validates_key_and_model_without_spending_tokens(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-5-mini-2025-08-07")
    captured: dict[str, object] = {}

    class FakeClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)
            self.models = self

        def list(self):
            return SimpleNamespace(data=[SimpleNamespace(id="gpt-5-mini-2025-08-07")])

    monkeypatch.setattr(preflight, "OpenAI", FakeClient)
    result = preflight.check_openai()
    assert result["status"] == "ok"
    assert result["model_available"] is True
    assert captured == {"api_key": "test-key", "timeout": 12.0, "max_retries": 0}
    assert "test-key" not in json.dumps(result)


def test_check_openai_sanitizes_unexpected_errors(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OPENAI_MODEL", "gpt-5-mini-2025-08-07")

    class BrokenClient:
        def __init__(self, **_kwargs):
            self.models = self

        def list(self):
            raise RuntimeError("api_key=sk-secret-value network failed")

    monkeypatch.setattr(preflight, "OpenAI", BrokenClient)
    result = preflight.check_openai()
    assert result["status"] == "error"
    assert "sk-secret-value" not in json.dumps(result)


@pytest.mark.asyncio
async def test_timed_probe_provider_reports_latency_and_usage() -> None:
    class Inner:
        settings = {"provider": "fake"}
        model = "fake-model"

        async def complete(self, messages, tools):
            return SimpleNamespace(
                usage=SimpleNamespace(
                    prompt_tokens=100,
                    completion_tokens=50,
                    total_tokens=150,
                    completion_tokens_details=SimpleNamespace(reasoning_tokens=10),
                )
            )

    timed = preflight._TimedProvider(Inner())
    await timed.complete([], [])
    assert timed.calls[0]["prompt_tokens"] == 100
    assert timed.calls[0]["completion_tokens"] == 50
    assert timed.calls[0]["reasoning_tokens"] == 10
    assert timed.calls[0]["elapsed_ms"] >= 0


def test_langfuse_check_reports_configuration_state(monkeypatch) -> None:
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    assert preflight.check_langfuse()["status"] == "not_configured"

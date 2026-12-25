from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from claimlens.contracts import ProviderTimeoutError
from runner.experiment import _artifact_directory, run_split


def test_artifact_directory_rejects_escapes_and_accepts_plain_names(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    root.mkdir()
    for bad in ("../escape", "a/b", "/tmp/escape", "..", ".", "with space", ""):
        with pytest.raises(ValueError, match="artifact_label"):
            _artifact_directory(root, bad)
    assert _artifact_directory(root, "v1-development-run_01") == (root / "v1-development-run_01").resolve()


def test_run_split_rejects_unsafe_artifact_label_before_loading_data_or_calling_provider(tmp_path: Path) -> None:
    class ExplodingProvider:
        def __init__(self) -> None:
            self.calls = 0

        async def complete(self, messages, tools):
            self.calls += 1
            raise ProviderTimeoutError("must not be called")

    output_root = tmp_path / "artifacts"
    provider = ExplodingProvider()
    with pytest.raises(ValueError, match="artifact_label"):
        asyncio.run(
            run_split(
                "v1",
                "development",
                data_dir=tmp_path / "missing-data",
                artifact_dir=output_root,
                artifact_label="../escape",
                tracer=None,
                provider=provider,
                verify_traces=False,
            )
        )
    assert provider.calls == 0
    assert not (tmp_path / "escape").exists()

from __future__ import annotations

import os
import shutil
from pathlib import Path

from claimlens.runner.verify import CANONICAL_ARTIFACTS, verify_artifact


ROOT = Path(__file__).resolve().parents[2]


def test_artifact_verification_works_without_local_csv_inputs(tmp_path: Path) -> None:
    repository = tmp_path / "repo"
    (repository / "artifacts").mkdir(parents=True)
    (repository / "evidence").mkdir()
    shutil.copytree(ROOT / "prompts", repository / "prompts")
    shutil.copy2(ROOT / "evidence" / "MANIFEST.json", repository / "evidence" / "MANIFEST.json")
    for name in CANONICAL_ARTIFACTS:
        os.symlink(ROOT / "artifacts" / name, repository / "artifacts" / name)

    results = [
        verify_artifact(Path("artifacts") / name, root=repository)
        for name in CANONICAL_ARTIFACTS
    ]

    assert all(result["status"] == "verified" for result in results)
    assert all(result["input_source"] == "saved_report_gold" for result in results)
    assert results[0]["metrics"]["joint_f1"] == 0.6655112651646448

from __future__ import annotations

from pathlib import Path

import pytest

from claimlens.report import ROOT, build_report, write_report


def test_report_matches_saved_bootstrap_and_completion_analysis() -> None:
    payload = build_report(ROOT)

    official = payload["official"]
    v1 = official["v1-development"]
    v2 = official["v2-development"]
    assert v1["joint_f1"] == pytest.approx(0.6655112651646448)
    assert v2["joint_f1"] == pytest.approx(0.71499176276771)
    assert official["delta"]["joint_f1"] == pytest.approx(v2["joint_f1"] - v1["joint_f1"])

    bootstrap = payload["bootstrap"]
    assert bootstrap["method"] == "paired_answer_aggregate"
    assert bootstrap["estimate"] == pytest.approx(official["delta"]["joint_f1"])
    assert bootstrap["lower"] <= bootstrap["estimate"] <= bootstrap["upper"]
    assert bootstrap["lower"] < 0 < bootstrap["upper"]

    completion = {row["name"]: row for row in payload["completion"]}
    assert completion["v1-development"]["ok"] == 22
    assert completion["v1-development"]["errors"] == 18
    assert completion["v2-development"]["ok"] == 26
    assert completion["v2-development"]["errors"] == 14
    assert completion["v2-development"]["error_types"] == {
        "invalid_output": 1,
        "provider_timeout": 13,
    }
    assert completion["v1-check"]["errors"] == 5
    assert completion["v2-check"]["errors"] == 1

    completed = {row["label"]: row for row in payload["completed_only"]}
    assert completed["v1 completed only"]["completed_answers"] == 22
    assert completed["v1 completed only"]["gold_claims"] == 201
    assert completed["v2 completed only"]["completed_answers"] == 26
    assert completed["v2 completed only"]["gold_claims"] == 239
    assert payload["both_completed"]["answers"] == 18
    assert payload["both_completed"]["v1"]["gold_claims"] == 163
    assert payload["check"]["v1-check"]["quality"] is None
    assert payload["check"]["v2-check"]["quality"] is None


def test_report_writer_emits_markdown_and_html(tmp_path: Path) -> None:
    markdown_path, html_path = write_report(ROOT, tmp_path)
    markdown = markdown_path.read_text(encoding="utf-8")
    html = html_path.read_text(encoding="utf-8")
    assert "# ClaimLens evaluation report" in markdown
    assert "Shared completed subset" in markdown
    assert "0.6655" in markdown and "0.7150" in markdown
    assert "<!doctype html>" in html
    assert "ClaimLens evaluation report" in html

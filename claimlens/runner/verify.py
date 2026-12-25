"""Offline verification of the four canonical ClaimLens artifacts.

The verifier never calls a provider, database, or network service.  It
re-evaluates saved outcomes against the saved development gold in the reports
(or against the local CSV inputs when they are present and match the recorded
hashes), checks artifact file consistency, and verifies the selected evidence
manifest hashes.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from claimlens.contracts import AnswerOutcome
from claimlens.loaders import csv_hashes, load_answers, load_gold
from harness.evaluator import evaluate_split


ROOT = Path(__file__).resolve().parents[2]
CANONICAL_ARTIFACTS = (
    "v1-development-corrected-final",
    "v2-development-corrected-final",
    "v1-check-corrected-final",
    "v2-check-corrected-final",
)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest(root: Path) -> dict[str, Any]:
    manifest = _read_json(root / "evidence" / "MANIFEST.json")
    problems: list[str] = []
    entries = manifest.get("files", [])
    if not isinstance(entries, list):
        raise AssertionError("evidence/MANIFEST.json files field must be a list")
    for item in entries:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            problems.append("invalid manifest entry")
            continue
        path = root / item["path"]
        if not path.is_file():
            problems.append(f"missing manifest file: {item['path']}")
            continue
        if path.stat().st_size != item.get("bytes"):
            problems.append(f"manifest size mismatch: {item['path']}")
            continue
        if _sha256(path) != item.get("sha256"):
            problems.append(f"manifest hash mismatch: {item['path']}")
    if problems:
        raise AssertionError("; ".join(problems[:10]))
    return {"status": "verified", "entries": len(entries)}


def verify_artifact(directory: Path, *, root: Path = ROOT) -> dict[str, Any]:
    directory = directory if directory.is_absolute() else root / directory
    report = _read_json(directory / "report.json")
    run = _read_json(directory / "run.json")
    outcomes = [
        AnswerOutcome.model_validate(row)
        for row in _read_json(directory / "outcomes.json")
    ]
    predictions = _read_json(directory / "predictions.json")
    split = str(report["split"])
    labeled = bool(report.get("labeled"))

    scheduled = run.get("scheduled_answer_ids")
    if not isinstance(scheduled, list) or not all(isinstance(item, str) for item in scheduled):
        raise AssertionError(f"scheduled_answer_ids missing or invalid for {directory}")
    scheduled_set = set(scheduled)
    if len(scheduled_set) != len(scheduled):
        raise AssertionError(f"duplicate scheduled answers for {directory}")
    outcome_ids = {outcome.answer_id for outcome in outcomes}
    if outcome_ids != scheduled_set or len(outcomes) != len(scheduled):
        raise AssertionError(f"outcomes do not cover scheduled answers for {directory}")

    file_hashes = run.get("file_hashes", {})
    if not isinstance(file_hashes, dict):
        file_hashes = {}
    prompt_key = f"prompts/{run.get('agent_version')}.txt"
    prompt_path = root / prompt_key
    if not prompt_path.is_file():
        raise AssertionError(f"missing prompt file: {prompt_key}")
    if file_hashes.get(prompt_key) != _sha256(prompt_path):
        raise AssertionError(f"prompt hash differs from saved run for {directory}")
    manifest = _read_json(root / "evidence" / "MANIFEST.json")
    for csv_name in ("answers.csv", "brand_facts.csv", "development_gold.csv"):
        recorded = file_hashes.get(csv_name)
        manifest_hash = manifest.get("csv_sha256", {}).get(csv_name)
        if recorded is not None and manifest_hash is not None and recorded != manifest_hash:
            raise AssertionError(f"saved run CSV hash differs from manifest for {directory}: {csv_name}")

    local_inputs = all((root / name).is_file() for name in ("answers.csv", "development_gold.csv"))
    if local_inputs:
        actual_csv_hashes = csv_hashes(root)
        for name, expected in file_hashes.items():
            if name in actual_csv_hashes and actual_csv_hashes[name] != expected:
                raise AssertionError(f"local CSV hash differs from saved run for {directory}: {name}")
        answers = load_answers(root / "answers.csv", split=split)
        answers = [answer for answer in answers if answer.answer_id in scheduled_set]
        if {answer.answer_id for answer in answers} != scheduled_set:
            raise AssertionError(f"local answers.csv does not contain scheduled split for {directory}")
        scheduled_answers: Any = answers
        input_source = "local_csv"
    else:
        scheduled_answers = list(scheduled)
        input_source = "saved_report_gold"

    gold_rows: Any
    if split == "development":
        if local_inputs:
            gold_rows = [
                claim
                for claim in load_gold(root / "development_gold.csv")
                if claim.answer_id in scheduled_set
            ]
        else:
            gold_rows = report.get("gold_claims", [])
    else:
        gold_rows = None

    result = evaluate_split(split, scheduled_answers, outcomes, gold_rows, labeled=labeled)
    actual = result.as_dict()
    stored_metrics = report.get("metrics")
    if actual["metrics"] != stored_metrics:
        raise AssertionError(
            f"stored metrics differ for {directory}: {actual['metrics']} != {stored_metrics}"
        )
    stored_outcomes = report.get("answer_outcomes")
    if stored_outcomes != [_model_dump(outcome) for outcome in outcomes]:
        raise AssertionError(f"report answer outcomes differ from outcomes.json for {directory}")
    if report.get("predictions") != predictions or actual["predictions"] != predictions:
        raise AssertionError(f"report predictions differ from predictions.json for {directory}")

    expected_counts = {
        "scheduled": len(scheduled),
        "answers": len(outcomes),
        "ok": sum(outcome.status == "ok" for outcome in outcomes),
        "errors": sum(outcome.status == "error" for outcome in outcomes),
        "predictions": len(predictions),
    }
    if run.get("counts") != expected_counts:
        raise AssertionError(f"run counts differ for {directory}: {run.get('counts')} != {expected_counts}")
    if split == "check":
        if labeled or report.get("gold_claims") not in ([], None) or report.get("matches") not in ([], None):
            raise AssertionError(f"check report exposes gold data for {directory}")
        for key in (
            "gold_claims",
            "matched_spans",
            "correct_labels",
            "extraction_precision",
            "extraction_recall",
            "extraction_f1",
            "joint_precision",
            "joint_recall",
            "joint_f1",
            "coverage",
            "per_label",
            "macro_f1",
            "confusion_matrix",
            "missed_ids",
            "unmatched_prediction_ids",
            "wrong_label_ids",
        ):
            if stored_metrics.get(key) is not None:
                raise AssertionError(f"check quality field is not null for {directory}: {key}")

    return {
        "artifact": directory.relative_to(root).as_posix()
        if directory.is_relative_to(root)
        else str(directory),
        "run_id": run.get("run_id"),
        "split": split,
        "input_source": input_source,
        "status": "verified",
        "metrics": stored_metrics,
    }


def _model_dump(outcome: AnswerOutcome) -> dict[str, Any]:
    return outcome.model_dump(mode="json")


def verify_all(root: Path = ROOT) -> dict[str, Any]:
    manifest = verify_manifest(root)
    artifacts = [verify_artifact(root / "artifacts" / name, root=root) for name in CANONICAL_ARTIFACTS]
    return {"status": "verified", "manifest": manifest, "artifacts": artifacts}


def main() -> int:
    try:
        result = verify_all(ROOT)
    except AssertionError as exc:
        print(f"VERIFY FAILED: {exc}")
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

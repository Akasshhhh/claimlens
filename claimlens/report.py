"""Generate the static evaluation report from saved artifacts.

The report is deterministic and offline: it reads the four canonical artifact
directories only.  It never calls a provider, database, or network service.
"""

from __future__ import annotations

import argparse
import html
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from claimlens.contracts import AnswerOutcome
from harness.comparison import compare_versions
from harness.evaluator import EvaluationResult, evaluate_split


ROOT = Path(__file__).resolve().parent.parent
CANONICAL_RUNS = {
    "v1-development": "v1-development-corrected-final",
    "v2-development": "v2-development-corrected-final",
    "v1-check": "v1-check-corrected-final",
    "v2-check": "v2-check-corrected-final",
}


@dataclass(frozen=True)
class Artifact:
    name: str
    directory: Path
    run: dict[str, Any]
    report: dict[str, Any]
    outcomes: list[AnswerOutcome]


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_artifact(root: Path, name: str) -> Artifact:
    directory = root / "artifacts" / CANONICAL_RUNS[name]
    return Artifact(
        name=name,
        directory=directory,
        run=_load_json(directory / "run.json"),
        report=_load_json(directory / "report.json"),
        outcomes=[
            AnswerOutcome.model_validate(row)
            for row in _load_json(directory / "outcomes.json")
        ],
    )


def _gold_from_report(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [row for row in report.get("gold_claims", []) if isinstance(row, dict)]


def _subset_result(artifact: Artifact, answer_ids: set[str]) -> EvaluationResult:
    outcomes = [outcome for outcome in artifact.outcomes if outcome.answer_id in answer_ids]
    gold = [
        claim
        for claim in _gold_from_report(artifact.report)
        if claim.get("answer_id") in answer_ids
    ]
    scheduled = sorted(answer_ids)
    return evaluate_split(
        str(artifact.report.get("split", "")),
        scheduled,
        outcomes,
        gold if artifact.report.get("labeled") else None,
        labeled=bool(artifact.report.get("labeled")),
    )


def _metric_row(label: str, metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": label,
        "gold_claims": metrics.get("gold_claims"),
        "predictions": metrics.get("predictions"),
        "matched_spans": metrics.get("matched_spans"),
        "correct_labels": metrics.get("correct_labels"),
        "answer_errors": metrics.get("answer_errors"),
        "extraction_precision": metrics.get("extraction_precision"),
        "extraction_recall": metrics.get("extraction_recall"),
        "extraction_f1": metrics.get("extraction_f1"),
        "joint_precision": metrics.get("joint_precision"),
        "joint_recall": metrics.get("joint_recall"),
        "joint_f1": metrics.get("joint_f1"),
        "coverage": metrics.get("coverage"),
        "macro_f1": metrics.get("macro_f1"),
    }


def _attempt_diagnostics(artifact: Artifact) -> dict[str, Any]:
    path = artifact.directory / "exchanges.jsonl"
    if not path.is_file():
        return {"attempt_errors_by_turn": {}, "terminal_error_attempts": {}}
    events = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    attempt_errors: Counter[str] = Counter()
    for event in events:
        if event.get("kind") == "provider_attempt" and event.get("phase") == "error":
            key = f"turn {event.get('turn')}, attempt {event.get('attempt')}: {event.get('error_type')}"
            attempt_errors[key] += 1
    terminal_attempts: Counter[str] = Counter()
    for event in events:
        if event.get("kind") == "answer_diagnostics" and event.get("error_type"):
            key = (
                f"{event.get('error_type')} after {event.get('attempts_used')} attempts "
                f"over {event.get('attempted_turns')} turns"
            )
            terminal_attempts[key] += 1
    return {
        "attempt_errors_by_turn": dict(sorted(attempt_errors.items())),
        "terminal_error_attempts": dict(sorted(terminal_attempts.items())),
    }


def _pct(value: float | None, digits: int = 4) -> str:
    if value is None:
        return "null"
    return f"{value:.{digits}f}"


def _pct_change(value: float | None) -> str:
    if value is None:
        return "null"
    return f"{value:+.{4}f}"


def build_report(root: Path = ROOT) -> dict[str, Any]:
    artifacts = {name: load_artifact(root, name) for name in CANONICAL_RUNS}
    dev1 = artifacts["v1-development"]
    dev2 = artifacts["v2-development"]
    comparison = compare_versions(
        dev1.directory / "report.json",
        dev2.directory / "report.json",
    )

    official = {
        "v1-development": _metric_row("v1 development", dev1.report["metrics"]),
        "v2-development": _metric_row("v2 development", dev2.report["metrics"]),
    }
    for key in ("extraction_precision", "extraction_recall", "extraction_f1",
                "joint_precision", "joint_recall", "joint_f1", "coverage", "macro_f1"):
        before, after = official["v1-development"][key], official["v2-development"][key]
        official.setdefault("delta", {})[key] = (
            after - before if before is not None and after is not None else None
        )

    completion: list[dict[str, Any]] = []
    for name, artifact in artifacts.items():
        outcomes = artifact.outcomes
        error_counts = Counter(outcome.error_type or "unknown" for outcome in outcomes if outcome.status == "error")
        completion.append(
            {
                "name": name,
                "split": artifact.run.get("split"),
                "scheduled": len(outcomes),
                "ok": sum(outcome.status == "ok" for outcome in outcomes),
                "errors": sum(outcome.status == "error" for outcome in outcomes),
                "error_types": dict(sorted(error_counts.items())),
                "predictions": artifact.report.get("metrics", {}).get("predictions"),
                "quality_available": artifact.report.get("labeled"),
                "attempt_diagnostics": _attempt_diagnostics(artifact),
            }
        )

    completed_only: list[dict[str, Any]] = []
    for name in ("v1-development", "v2-development"):
        artifact = artifacts[name]
        ok_ids = {outcome.answer_id for outcome in artifact.outcomes if outcome.status == "ok"}
        result = _subset_result(artifact, ok_ids)
        completed_only.append(
            _metric_row(f"{artifact.run.get('agent_version')} completed only", result.metrics.model_dump(mode="json"))
        )
        completed_only[-1]["completed_answers"] = len(ok_ids)

    both_ok = sorted(
        {outcome.answer_id for outcome in dev1.outcomes if outcome.status == "ok"}
        & {outcome.answer_id for outcome in dev2.outcomes if outcome.status == "ok"}
    )
    both_results = {
        "v1-development": _subset_result(dev1, set(both_ok)).metrics.model_dump(mode="json"),
        "v2-development": _subset_result(dev2, set(both_ok)).metrics.model_dump(mode="json"),
    }
    both_completed = {
        "answers": len(both_ok),
        "answer_ids": both_ok,
        "v1": _metric_row("v1", both_results["v1-development"]),
        "v2": _metric_row("v2", both_results["v2-development"]),
        "joint_f1_delta": (
            both_results["v2-development"]["joint_f1"] - both_results["v1-development"]["joint_f1"]
        ),
    }

    check_summary = {}
    for name in ("v1-check", "v2-check"):
        artifact = artifacts[name]
        metrics = artifact.report.get("metrics", {})
        check_summary[name] = {
            "scheduled": len(artifact.outcomes),
            "ok": sum(outcome.status == "ok" for outcome in artifact.outcomes),
            "errors": sum(outcome.status == "error" for outcome in artifact.outcomes),
            "predictions": metrics.get("predictions"),
            "quality": metrics.get("joint_f1"),
        }

    return {
        "schema_version": "claimlens-offline-report-v1",
        "source_revision": dev1.run.get("source_revision"),
        "model": dev1.run.get("model"),
        "settings": dev1.run.get("settings"),
        "dataset_version": dev1.run.get("dataset_version"),
        "fact_version": dev1.run.get("fact_version"),
        "evaluator_version": dev1.run.get("evaluator_version"),
        "official": official,
        "per_label": comparison.per_label_regressions,
        "bootstrap": comparison.paired_bootstrap_ci.as_dict(),
        "completion": completion,
        "completed_only": completed_only,
        "both_completed": both_completed,
        "check": check_summary,
        "claim_flips": {
            "fixed_count": comparison.claim_flip_table.get("fixed_count"),
            "regressed_count": comparison.claim_flip_table.get("regressed_count"),
            "table": comparison.claim_flip_table.get("flip_table"),
        },
    }


def render_markdown(payload: dict[str, Any]) -> str:
    official = payload["official"]
    v1, v2, delta = official["v1-development"], official["v2-development"], official["delta"]
    lines: list[str] = []
    lines.append("# ClaimLens evaluation report")
    lines.append("")
    lines.append(
        "Generated offline from the four saved artifact directories. "
        "No provider, database, or network call is made by `make report`."
    )
    lines.append("")
    lines.append(
        f"Source revision `{payload['source_revision']}` · model `{payload['model']}` · "
        f"dataset `{payload['dataset_version']}` · facts `{payload['fact_version']}` · "
        f"evaluator `{payload['evaluator_version']}`."
    )
    lines.append("")
    lines.append("## Protocol")
    lines.append("")
    lines.append(
        "`G` = gold sentences, `P` = accepted predictions, `M` = exact span matches, "
        "`C` = exact matches with the correct label. Extraction precision = `M/P`, "
        "recall = `M/G`, F1 = `2M/(P+G)`. Joint precision = `C/P`, recall = `C/G`, "
        "F1 = `2C/(P+G)`. Coverage = `C/G`. Macro F1 is the unweighted mean of "
        "per-label F1 over supported, contradicted, and unknown. Answer errors are "
        "terminal: they emit no predictions, and all gold claims for that answer "
        "remain in `G` as misses. Check-split quality fields are `null` because the "
        "labels are not available to this offline report."
    )
    lines.append("")
    lines.append("## Development: official end-to-end metrics (all 40 scheduled answers)")
    lines.append("")
    lines.append("| Metric | v1 | v2 | Delta |")
    lines.append("|---|---:|---:|---:|")
    ok_by_name = {row["name"]: row["ok"] for row in payload["completion"]}
    lines.append(f"| Answers OK | {ok_by_name['v1-development']}/40 | {ok_by_name['v2-development']}/40 | {ok_by_name['v2-development'] - ok_by_name['v1-development']:+d} |")
    lines.append(f"| Errors | {v1['answer_errors']} | {v2['answer_errors']} | {v2['answer_errors'] - v1['answer_errors']:+d} |")
    lines.append(f"| Gold claims (G) | {v1['gold_claims']} | {v2['gold_claims']} | {v2['gold_claims'] - v1['gold_claims']:+d} |")
    lines.append(f"| Predictions (P) | {v1['predictions']} | {v2['predictions']} | {v2['predictions'] - v1['predictions']:+d} |")
    lines.append(f"| Exact spans (M) | {v1['matched_spans']} | {v2['matched_spans']} | {v2['matched_spans'] - v1['matched_spans']:+d} |")
    lines.append(f"| Correct labels (C) | {v1['correct_labels']} | {v2['correct_labels']} | {v2['correct_labels'] - v1['correct_labels']:+d} |")
    for label, key in (
        ("Extraction precision", "extraction_precision"),
        ("Extraction recall", "extraction_recall"),
        ("Extraction F1", "extraction_f1"),
        ("Joint precision", "joint_precision"),
        ("Joint recall", "joint_recall"),
        ("Joint F1 (headline)", "joint_f1"),
        ("Coverage (C/G)", "coverage"),
        ("Macro label F1", "macro_f1"),
    ):
        lines.append(f"| {label} | {_pct(v1[key])} | {_pct(v2[key])} | {_pct_change(delta[key])} |")
    bootstrap = payload["bootstrap"]
    lines.append("")
    lines.append("### Uncertainty")
    lines.append("")
    lines.append(
        f"Observed joint-F1 delta `{_pct(delta['joint_f1'], 6)}`. "
        f"Paired bootstrap over answers ({bootstrap['method']}): estimate "
        f"`{_pct(bootstrap['estimate'], 6)}`, 95% CI "
        f"[`{_pct(bootstrap['lower'], 6)}`, `{_pct(bootstrap['upper'], 6)}`] "
        f"from {bootstrap['resamples']} resamples over {bootstrap['answers']} answers, "
        f"seed {bootstrap['seed']}. The interval includes zero, so the development "
        "difference is not statistically conclusive."
    )
    lines.append("")
    lines.append("## Per-label development results")
    lines.append("")
    lines.append("| Label | v1 precision | v1 recall | v1 F1 | v2 precision | v2 recall | v2 F1 | Delta F1 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for label in ("supported", "contradicted", "unknown"):
        row = payload["per_label"][label]
        a, b = row["v1"], row["v2"]
        lines.append(
            f"| {label} | {_pct(a.get('precision'))} | {_pct(a.get('recall'))} | {_pct(a.get('f1'))} "
            f"| {_pct(b.get('precision'))} | {_pct(b.get('recall'))} | {_pct(b.get('f1'))} "
            f"| {_pct_change(row.get('delta_f1'))} |"
        )
    lines.append("")
    lines.append("## Completion and error analysis")
    lines.append("")
    lines.append("| Run | Scheduled | OK | Errors | Error rate | Error types | Predictions |")
    lines.append("|---|---:|---:|---:|---:|---|---:|")
    for row in payload["completion"]:
        error_types = ", ".join(f"{k}: {v}" for k, v in row["error_types"].items()) or "none"
        lines.append(
            f"| {row['name']} | {row['scheduled']} | {row['ok']} | {row['errors']} "
            f"| {row['errors'] / row['scheduled']:.1%} | {error_types} | {row['predictions']} |"
        )
    lines.append("")
    lines.append("Provider-attempt diagnostics from the sanitized exchange logs:")
    lines.append("")
    for row in payload["completion"]:
        diagnostics = row["attempt_diagnostics"]
        attempt_errors = diagnostics["attempt_errors_by_turn"]
        if not attempt_errors:
            continue
        lines.append(f"- **{row['name']}**: " + "; ".join(f"{key} ({count})" for key, count in attempt_errors.items()))
    lines.append("")
    lines.append("## Exploratory: completed answers only")
    lines.append("")
    lines.append(
        "These quality metrics restrict the split to answers that completed with "
        "status `ok`. They are exploratory, not the headline protocol: the subset is "
        "selected by a post-outcome condition and differs between versions."
    )
    lines.append("")
    lines.append("| Run | Completed answers | Gold claims (G) | Predictions (P) | Extraction P/R/F1 | Joint P/R/F1 | Coverage | Macro F1 |")
    lines.append("|---|---:|---:|---:|---|---|---:|---:|")
    for row in payload["completed_only"]:
        lines.append(
            f"| {row['label']} | {row['completed_answers']}/40 | {row['gold_claims']} | {row['predictions']} "
            f"| {_pct(row['extraction_precision'])} / {_pct(row['extraction_recall'])} / {_pct(row['extraction_f1'])} "
            f"| {_pct(row['joint_precision'])} / {_pct(row['joint_recall'])} / {_pct(row['joint_f1'])} "
            f"| {_pct(row['coverage'])} | {_pct(row['macro_f1'])} |"
        )
    both = payload["both_completed"]
    lines.append("")
    lines.append("### Shared completed subset (both versions returned `ok`)")
    lines.append("")
    lines.append(
        f"On the {both['answers']} answers completed by both versions "
        f"(gold claims G={both['v1']['gold_claims']}, predictions P={both['v1']['predictions']} per run), "
        f"joint F1 is {_pct(both['v1']['joint_f1'])} for v1 and "
        f"{_pct(both['v2']['joint_f1'])} for v2 (delta {_pct_change(both['joint_f1_delta'])}). "
        "The full 40-answer gain is therefore concentrated in answers where the "
        "versions differ in completion status."
    )
    lines.append("")
    lines.append("## Check split (labels held out)")
    lines.append("")
    lines.append("| Run | Scheduled | OK | Errors | Predictions | Quality metrics |")
    lines.append("|---|---:|---:|---:|---:|---|")
    for name, row in payload["check"].items():
        lines.append(
            f"| {name} | {row['scheduled']} | {row['ok']} | {row['errors']} "
            f"| {row['predictions']} | {row['quality']} (labels unavailable) |"
        )
    lines.append("")
    lines.append("## Claim state transitions (development)")
    lines.append("")
    flips = payload["claim_flips"]
    lines.append(
        f"{flips['fixed_count']} gold claims moved to `correct` and "
        f"{flips['regressed_count']} moved away from `correct` between v1 and v2. "
        "These transitions include answer-level completion changes and are not a "
        "pure prompt-effect measurement."
    )
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    for item in (
        "Only 40 development answers and 10 check answers are available; the paired bootstrap interval includes zero even on development.",
        "Only one saved live run exists per version and split; run-to-run variance was not measured.",
        "Completion differs between v1 and v2 (22/40 vs 26/40 development) and the shared-completed subset shows only a small difference; the headline gain is not evidence of a general quality improvement.",
        "The cause of the provider timeouts is not proven. The 15-second per-request limit was kept in the original artifacts; later code disables hidden SDK retries so the explicit one-retry policy is the only retry layer.",
        "Check-split labels are unavailable offline, so no check quality metric is reported.",
        "The v2 prompt and the shared deterministic validation/filter changes are confounded relative to the earlier historical frozen runs; both corrected final runs share one source revision and differ in prompt version.",
    ):
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## Reproduction")
    lines.append("")
    lines.append("```bash")
    lines.append("make test")
    lines.append("make verify")
    lines.append("make report")
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def render_html(markdown: str) -> str:
    def inline(text: str) -> str:
        escaped = html.escape(text)
        # The report is generated by this module; only simple code spans and
        # strong markers are needed for readable HTML.
        escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
        escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
        return escaped

    out: list[str] = []
    in_code = False
    in_table = False
    in_list = False

    def close_blocks() -> None:
        nonlocal in_table, in_list
        if in_table:
            out.append("</tbody></table>")
            in_table = False
        if in_list:
            out.append("</ul>")
            in_list = False

    for line in markdown.splitlines():
        if line.startswith("```"):
            close_blocks()
            if in_code:
                out.append("</code></pre>")
                in_code = False
            else:
                out.append("<pre><code>")
                in_code = True
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if all(cell and set(cell) <= set("-: ") for cell in cells):
                continue
            if not in_table:
                if in_list:
                    out.append("</ul>")
                    in_list = False
                out.append("<table><thead><tr>" + "".join(f"<th>{inline(c)}</th>" for c in cells) + "</tr></thead><tbody>")
                in_table = True
            else:
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>")
            continue
        if in_table:
            out.append("</tbody></table>")
            in_table = False
        if line.startswith("### "):
            close_blocks()
            out.append(f"<h3>{inline(line[4:])}</h3>")
        elif line.startswith("## "):
            close_blocks()
            out.append(f"<h2>{inline(line[3:])}</h2>")
        elif line.startswith("# "):
            close_blocks()
            out.append(f"<h1>{inline(line[2:])}</h1>")
        elif stripped.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(stripped[2:])}</li>")
        elif not stripped:
            close_blocks()
        else:
            close_blocks()
            out.append(f"<p>{inline(stripped)}</p>")
    close_blocks()
    if in_code:
        out.append("</code></pre>")
    body = "\n".join(out)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClaimLens evaluation report</title>
<style>
body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; max-width: 1100px; margin: 2rem auto; padding: 0 1rem; color: #1f2937; line-height: 1.45; }}
table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; font-size: 0.92rem; }}
th, td {{ border: 1px solid #d1d5db; padding: 0.4rem 0.55rem; text-align: left; vertical-align: top; }}
th {{ background: #f3f4f6; }}
code {{ background: #f3f4f6; padding: 0.1rem 0.25rem; border-radius: 3px; }}
pre {{ background: #111827; color: #f9fafb; padding: 1rem; border-radius: 6px; overflow-x: auto; }}
pre code {{ background: transparent; padding: 0; }}
li {{ margin: 0.25rem 0; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def write_report(root: Path = ROOT, output_dir: Path | None = None) -> tuple[Path, Path]:
    output = output_dir or root / "reports"
    output.mkdir(parents=True, exist_ok=True)
    payload = build_report(root)
    markdown = render_markdown(payload)
    markdown_path = output / "claimlens-report.md"
    html_path = output / "claimlens-report.html"
    markdown_path.write_text(markdown, encoding="utf-8", newline="\n")
    html_path.write_text(render_html(markdown), encoding="utf-8", newline="\n")
    return markdown_path, html_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the offline ClaimLens report.")
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    markdown_path, html_path = write_report(output_dir=args.output_dir)
    print(json.dumps({"markdown": str(markdown_path), "html": str(html_path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

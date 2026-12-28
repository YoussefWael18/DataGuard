"""Human-readable (Markdown) and machine-readable (JSON) reports."""
from __future__ import annotations

from pathlib import Path

from ..core.utils import write_json

DISCLAIMER = ("Research prototype. This is a technical finding about purpose consistency, "
              "not legal advice and not a compliance determination. A human must review every WARN and FAIL.")


def _list(items) -> str:
    return ", ".join(f"`{i}`" for i in items) if items else "none"


def result_to_markdown(r: dict) -> str:
    lines = [
        f"# DataGuard AI finding: {r['operation_id']}", "",
        f"> {DISCLAIMER}", "",
        "| Item | Value |", "|---|---|",
        f"| Dataset | `{r.get('dataset_id')}` (version {r.get('dataset_version')}) |",
        f"| Operation | `{r['operation_id']}` |",
        f"| Approved purpose | {r.get('approved_purpose')} |",
        f"| Operation purpose | {r.get('operation_purpose') or '*not declared*'} |",
        f"| Fields used | {_list(r.get('fields_used'))} |",
        f"| Classification | **{r['classification']}** |",
        f"| Decision | **{r['decision']}** |",
        f"| Rule score | {r.get('rule_score')} |",
        f"| Triggered rule | `{r.get('triggered_rule')}` |",
        f"| Human review required | {r.get('human_review_required')} |",
        f"| Evidence ID | `{r.get('evidence_id')}` |",
        "", "## Explanation", "", r.get("reason", ""), "",
        "## Rules evaluated", "",
    ]
    lines += [f"- `{x['rule_id']}` ({x['severity']}): {x['message']}" for x in r.get("rules", [])] or ["- none"]
    lines += ["", "## Lineage", ""]
    path = r.get("lineage_path") or []
    lines.append(" → ".join(f"`{p}`" for p in path) if path else "No lineage path was recorded for this operation.")
    lines += ["", "## Downstream impact", ""]
    imp = r.get("impact")
    if imp:
        lines += [
            f"- Original dataset: `{imp['original_dataset']}`",
            f"- Operation that caused the finding: `{imp['operation']}`",
            f"- Fields used: {_list(imp['fields_used'])}",
            f"- Intermediate assets: {_list(imp['intermediate_assets'])}",
            f"- Direct output: `{imp['direct_output']}`",
            f"- Additional downstream assets: {_list(imp['additional_downstream'])}",
            f"- Lineage traced: {imp['lineage_traced']}",
        ]
        lines += [f"- Full lineage path: {' → '.join(f'`{p}`' for p in p_)}" for p_ in imp["full_lineage_paths"]]
    else:
        lines.append("No affected assets (compatible use).")
    lines += ["", "## Review", "", f"Status: {r.get('review_status')}  ", f"Reviewer note: {r.get('reviewer_note') or '-'}", ""]
    return "\n".join(lines)


def summary_markdown(results: list[dict], title: str = "DataGuard AI run summary") -> str:
    lines = [f"# {title}", "", f"> {DISCLAIMER}", "",
             "| Operation | Purpose | Classification | Decision | Rule | Affected assets |", "|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| `{r['operation_id']}` | {r.get('operation_purpose') or '*not declared*'} | {r['classification']} | "
                     f"{r['decision']} | `{r.get('triggered_rule')}` | {_list(r.get('affected_assets'))} |")
    return "\n".join(lines) + "\n"


def write_result_reports(result: dict, directory) -> tuple[Path, Path]:
    directory = Path(directory)
    json_path = write_json(directory / f"{result['operation_id']}.json", result)
    md_path = directory / f"{result['operation_id']}.md"
    md_path.write_text(result_to_markdown(result), encoding="utf-8")
    return json_path, md_path

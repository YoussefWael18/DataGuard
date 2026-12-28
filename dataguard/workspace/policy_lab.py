"""What if the policy changed? Re-judge the operations of a finished run under an edited policy.

Uses the run's own lineage, observations and column-access records, so no data is needed and nothing is
rerun. The stored run and the policy files are not modified: the answer is a comparison plus a YAML snippet.
"""
from __future__ import annotations

import copy
from pathlib import Path

import yaml

from ..core.utils import read_json
from ..lineage.graph import LineageGraph
from ..policy.policy import normalize
from ..propagation import detect_propagated, diff_policies, effective_policy

ACTIONS = ("forbid", "revoke", "alias", "restrict")


class PolicyEditError(ValueError):
    """The edit is not valid. The message is safe to show."""


def edit_policy(manifest: dict, policy: dict, action: str, value: str, use: str | None = None) -> dict:
    """forbid a purpose | revoke an approved use | accept an alias of an approved use | restrict a column."""
    value = str(value or "").strip()
    if action not in ACTIONS:
        raise PolicyEditError(f"action must be one of {', '.join(ACTIONS)}")
    if not normalize(value):
        raise PolicyEditError("enter a purpose or a column")
    new = copy.deepcopy(policy)
    if action == "forbid":
        new["forbidden_uses_extra"] = list(new.get("forbidden_uses_extra", [])) + [value]
    elif action == "revoke":
        if value not in list(manifest["allowed_uses"]) + list(policy.get("allowed_uses_extra", [])):
            raise PolicyEditError(f"'{value}' is not an approved use")
        new["removed_allowed_uses"] = list(new.get("removed_allowed_uses", [])) + [value]
    elif action == "restrict":
        new["restricted_fields"] = sorted(set(new.get("restricted_fields", [])) | {value})
    else:
        if use not in list(manifest["allowed_uses"]) + list(policy.get("allowed_uses_extra", [])):
            raise PolicyEditError("choose the approved use that this wording means")
        aliases = new.setdefault("aliases", {}).setdefault("allowed", {})
        aliases[use] = list(aliases.get(use, [])) + [value]
    new["policy_version"] = f"{policy.get('policy_version')}+draft"
    return new


def what_if(run_dir, action: str, value: str, use: str | None = None) -> dict:
    run_dir = Path(run_dir)
    manifest, policy, operations = (read_json(run_dir / "config" / f"{n}.json")
                                    for n in ("manifest", "policy", "operations"))
    graph = LineageGraph.load(run_dir / "graphs" / "lineage.json")
    new_policy = edit_policy(manifest, policy, action, value, use)
    rows, before_root, after_root = [], None, None
    for op in operations:
        ev = read_json(run_dir / "evidence" / f"{op['operation_id']}.json")["inputs"]
        (root_id, before_root), = ev["roots"].items()
        after_root = effective_policy(manifest, new_policy, registered_source=before_root["registered_source"])
        before, after = (detect_propagated(graph, {root_id: r}, op, observation_status=ev["observation_status"],
                                           columns=ev["columns"], access=ev.get("access") or None)
                         for r in (before_root, after_root))
        rows.append({"operation_id": op["operation_id"], "purpose": before["operation_purpose"],
                     "before": before["decision"], "after": after["decision"], "changed": before["decision"] != after["decision"],
                     "reason": after["reason"], "affected_assets": after["affected_assets"]})
    changed_keys = {k: new_policy[k] for k in new_policy if k != "policy_version" and new_policy[k] != policy.get(k)}
    if action == "alias":  # show only the new line, not the whole alias table
        changed_keys = {"aliases": {"allowed": {use: [value]}}}
    return {"operations": rows, "diff": diff_policies(before_root, after_root) if rows else None,
            "yaml": yaml.safe_dump(changed_keys, sort_keys=False, allow_unicode=True)}

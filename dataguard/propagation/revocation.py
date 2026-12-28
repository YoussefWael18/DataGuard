"""Replay operations under two policy versions to find descendants that became incompatible."""
from __future__ import annotations

from ..lineage.graph import LineageGraph
from .detector import detect_propagated


def replay_policy_change(graph: LineageGraph, roots_before: dict, roots_after: dict, operations: list[dict], *,
                         observation_status: dict | None = None, flags: dict | None = None) -> dict:
    """Re-evaluate each operation under the policy before and after a change.

    newly_incompatible = INCOMPATIBLE after the change but not before.
    """
    out = {}
    for op in operations:
        st = (observation_status or {}).get(op["operation_id"])
        before = detect_propagated(graph, roots_before, op, observation_status=st, flags=flags)
        after = detect_propagated(graph, roots_after, op, observation_status=st, flags=flags)
        out[op["operation_id"]] = {
            "before": before["classification"], "after": after["classification"],
            "before_decision": before["decision"], "after_decision": after["decision"],
            "newly_incompatible": after["classification"] == "INCOMPATIBLE" and before["classification"] != "INCOMPATIBLE",
            "after_result": after,
        }
    return out

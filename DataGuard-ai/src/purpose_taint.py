"""Versioned, immutable purpose-taint propagation over a lineage graph.

Model
  * Each registered dataset is a root with an effective policy (manifest lists +
    policy aliases, keywords and restricted fields) and a version/hash.
  * Every derived asset gets an immutable TaintRecord computed from its parents:
      allowed    = intersection of parents' allowed purposes   (most restrictive)
      forbidden  = union of parents' forbidden purposes
      restricted = union of parents' restricted fields
      unknown    = any parent unknown, or no parents (missing lineage)  -> never implicit allow
    Records are never mutated. A new policy creates new records.
  * detect_propagated() checks an operation's declared purpose against the policy
    inherited by its inputs, and reports the restrictive ancestor and policy path.
  * replay_policy_change() re-evaluates operations under two policy states to find
    descendants that become incompatible after a tightening or revocation.

Scope
  This is a research prototype. It is deterministic and offline. It does not
  observe operations itself (see runtime_lineage.py for its limited evidence) and
  it does not decide legal questions.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import networkx as nx

from .lineage import LineageGraph
from .operation import KNOWN_KINDS, declared_target
from .policy import effective_uses, forbidden_keyword_hit, normalize
from .utils import sha256_obj, sha256_text

LINEAGE_RANK = {"missing": 0, "declared": 1, "observed": 2}
EVIDENCE_FOR_LINEAGE = {"missing": "missing", "declared": "declared_metadata", "observed": "observed_runtime"}
SEVERITY = {"PASS": 0, "WARN": 1, "FAIL": 2}
DEFAULT_FLAGS = {"use_taint": True, "use_observation": True, "use_fields": True,
                 "use_lineage": True, "use_version": True}


# --------------------------------------------------------------------------
# purposes and policies
# --------------------------------------------------------------------------
def purpose_id(label: str) -> str:
    """Stable ID for a purpose: a hash of its normalised wording. Equal wording gives equal IDs."""
    n = normalize(label)
    return "P-" + sha256_text(n)[:10] if n else "P-none"


def effective_policy(manifest: dict, policy: dict, *, registered_source: str = "declared") -> dict:
    """Effective policy of one dataset, with a canonical hash.

    registered_source says whether the registration itself was observed at runtime
    ("observed") or only declared in the manifest ("declared").
    """
    allowed, forbidden = effective_uses(manifest, policy)
    aliases = policy.get("aliases") or {}
    a_terms = {normalize(u) for u in allowed}
    f_terms = {normalize(u) for u in forbidden}
    for use, alts in (aliases.get("allowed") or {}).items():
        if use in allowed:
            a_terms |= {normalize(x) for x in alts}
    for use, alts in (aliases.get("forbidden") or {}).items():
        if use in forbidden:
            f_terms |= {normalize(x) for x in alts}
    eff = {
        "dataset_id": manifest["dataset_id"],
        "policy_version": str(policy.get("policy_version")),
        "allowed": sorted(a_terms),
        "forbidden": sorted(f_terms),
        "keywords": sorted(str(k) for k in policy.get("forbidden_keywords", [])),
        "restricted": sorted(str(f) for f in policy.get("restricted_fields", [])),
        "field_decision": policy.get("field_violation_decision", "WARN"),
        "registered_source": registered_source,
    }
    eff["policy_hash"] = policy_hash_of(eff)
    return eff


def policy_hash_of(eff: dict) -> str:
    """SHA-256 of the canonical effective policy (no timestamps, no registration source)."""
    core = {k: eff[k] for k in ("dataset_id", "policy_version", "allowed", "forbidden", "keywords",
                                "restricted", "field_decision")}
    return sha256_obj(core)


def diff_policies(old: dict, new: dict) -> dict:
    """Deterministic difference between two effective policies."""
    def delta(key):
        a, b = set(old[key]), set(new[key])
        return sorted(b - a), sorted(a - b)

    add_a, rem_a = delta("allowed")
    add_f, rem_f = delta("forbidden")
    add_r, rem_r = delta("restricted")
    add_k, rem_k = delta("keywords")
    field_changed = old["field_decision"] != new["field_decision"]
    tightened = bool(add_f or add_r or rem_a or add_k or (field_changed and new["field_decision"] == "FAIL"))
    return {
        "from_version": old["policy_version"], "to_version": new["policy_version"],
        "from_hash": old["policy_hash"], "to_hash": new["policy_hash"],
        "added_allowed": add_a, "removed_allowed": rem_a,
        "added_forbidden": add_f, "removed_forbidden": rem_f,
        "added_restricted": add_r, "removed_restricted": rem_r,
        "added_keywords": add_k, "removed_keywords": rem_k,
        "field_decision_changed": field_changed,
        "tightened": tightened,
    }


# --------------------------------------------------------------------------
# immutable taint records
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class TaintRecord:
    asset_id: str
    origin_datasets: tuple
    parents: tuple
    allowed: tuple
    forbidden: tuple
    keywords: tuple
    restricted: tuple
    field_decision: str
    sources: tuple            # ((source_dataset, policy_hash, forbidden_terms), ...)
    policy_versions: tuple    # ((version, policy_hash), ...)
    creating_operation: str | None
    lineage_source: str       # missing | declared | observed
    evidence_strength: str
    unknown: bool
    run_id: str | None = field(default=None, compare=False)

    def core(self) -> dict:
        """Everything that defines the record. run_id is excluded so reruns hash identically."""
        return {
            "asset_id": self.asset_id, "origin_datasets": list(self.origin_datasets),
            "parents": list(self.parents), "allowed": list(self.allowed), "forbidden": list(self.forbidden),
            "keywords": list(self.keywords), "restricted": list(self.restricted),
            "field_decision": self.field_decision,
            "sources": [[s, h, list(f)] for s, h, f in self.sources],
            "policy_versions": [list(p) for p in self.policy_versions],
            "creating_operation": self.creating_operation, "lineage_source": self.lineage_source,
            "evidence_strength": self.evidence_strength, "unknown": self.unknown,
        }

    def record_hash(self) -> str:
        return sha256_obj(self.core())


def root_record(asset_id: str, eff: dict) -> TaintRecord:
    observed = eff.get("registered_source") == "observed"
    lin = "observed" if observed else "declared"
    return TaintRecord(
        asset_id=asset_id,
        origin_datasets=(eff["dataset_id"],),
        parents=(),
        allowed=tuple(eff["allowed"]),
        forbidden=tuple(eff["forbidden"]),
        keywords=tuple(eff["keywords"]),
        restricted=tuple(eff["restricted"]),
        field_decision=eff["field_decision"],
        sources=((eff["dataset_id"], eff["policy_hash"], tuple(eff["forbidden"])),),
        policy_versions=((eff["policy_version"], eff["policy_hash"]),),
        creating_operation=None,
        lineage_source=lin,
        evidence_strength=EVIDENCE_FOR_LINEAGE[lin],
        unknown=False,
    )


def combine(asset_id: str, parents: list, *, creating_operation: str | None = None,
            lineage_source: str = "observed", parent_ids=None, run_id: str | None = None) -> TaintRecord:
    """Conservative combination of parent records. No parents means unknown lineage."""
    parent_ids = sorted(parent_ids if parent_ids is not None else [p.asset_id for p in parents])
    if not parents:
        return TaintRecord(
            asset_id=asset_id, origin_datasets=(), parents=tuple(parent_ids), allowed=(), forbidden=(),
            keywords=(), restricted=(), field_decision="WARN", sources=(), policy_versions=(),
            creating_operation=creating_operation, lineage_source="missing", evidence_strength="missing",
            unknown=True, run_id=run_id,
        )
    allowed = set(parents[0].allowed)
    for p in parents[1:]:
        allowed &= set(p.allowed)
    forbidden, keywords, restricted, origins = set(), set(), set(), set()
    sources, versions = set(), set()
    for p in parents:
        forbidden |= set(p.forbidden)
        keywords |= set(p.keywords)
        restricted |= set(p.restricted)
        origins |= set(p.origin_datasets)
        sources |= set(p.sources)
        versions |= set(p.policy_versions)
    field_decision = "FAIL" if any(p.field_decision == "FAIL" for p in parents) else "WARN"
    lin = min([lineage_source] + [p.lineage_source for p in parents], key=LINEAGE_RANK.get)
    unknown = any(p.unknown for p in parents) or lin == "missing"
    return TaintRecord(
        asset_id=asset_id,
        origin_datasets=tuple(sorted(origins)),
        parents=tuple(parent_ids),
        allowed=tuple(sorted(allowed)),
        forbidden=tuple(sorted(forbidden)),
        keywords=tuple(sorted(keywords)),
        restricted=tuple(sorted(restricted)),
        field_decision=field_decision,
        sources=tuple(sorted(sources)),
        policy_versions=tuple(sorted(versions)),
        creating_operation=creating_operation,
        lineage_source=lin,
        evidence_strength=EVIDENCE_FOR_LINEAGE[lin],
        unknown=unknown,
        run_id=run_id,
    )


class TaintStore:
    """Asset -> TaintRecord. A record is written once; overwriting raises."""

    def __init__(self) -> None:
        self._records: dict[str, TaintRecord] = {}

    def put(self, record: TaintRecord) -> None:
        if record.asset_id in self._records:
            raise ValueError(f"immutable: {record.asset_id} already has a taint record")
        self._records[record.asset_id] = record

    def get(self, asset_id: str) -> TaintRecord | None:
        return self._records.get(asset_id)

    def __contains__(self, asset_id: str) -> bool:
        return asset_id in self._records

    def __len__(self) -> int:
        return len(self._records)

    def items(self):
        return sorted(self._records.items())


def build_taints(graph: LineageGraph, roots: dict, *, observation_aware: bool = True,
                 lineage_aware: bool = True) -> TaintStore:
    """Propagate records through the graph in topological order.

    roots: {dataset_asset_id: effective_policy}. observation_aware=False treats every
    edge as declared. lineage_aware=False ignores edges, so every derived asset is unknown.
    """
    store = TaintStore()
    for node in nx.topological_sort(graph.g):
        if node in roots:
            store.put(root_record(node, roots[node]))
            continue
        creating = graph.g.nodes[node].get("operation_id")
        preds = sorted(graph.g.predecessors(node)) if lineage_aware else []
        if not preds:
            store.put(combine(node, [], creating_operation=creating, parent_ids=[]))
            continue
        edge_kinds = [graph.edge_source_kind(p, node) if observation_aware else "declared" for p in preds]
        lin = min(edge_kinds, key=LINEAGE_RANK.get)
        store.put(combine(node, [store.get(p) for p in preds], creating_operation=creating,
                          lineage_source=lin, parent_ids=preds))
    return store


# --------------------------------------------------------------------------
# ancestors, restrictive sources, policy paths
# --------------------------------------------------------------------------
def restrictive_sources(record: TaintRecord, term: str) -> list[tuple[str, str]]:
    """(source_dataset, policy_hash) pairs whose policy forbids the normalised purpose term."""
    return sorted((s, h) for s, h, forb in record.sources if term in forb)


def restrictive_ancestor(graph: LineageGraph, store: TaintStore, asset_id: str, term: str) -> dict | None:
    rec = store.get(asset_id)
    if rec is None:
        return None
    hits = restrictive_sources(rec, term)
    if not hits:
        return None
    source, phash = hits[0]  # deterministic: lexicographically first
    return {"source": source, "policy_hash": phash, "path": graph.get_lineage_path(source, asset_id) or [],
            "candidates": [s for s, _ in hits]}


def nearest_root(graph: LineageGraph, asset_id: str, roots: dict) -> str | None:
    if asset_id in roots:
        return asset_id
    anc = sorted(a for a in graph.get_upstream_assets(asset_id) if a in roots)
    return anc[0] if anc else None


def policy_path(graph: LineageGraph, asset_id: str, roots: dict) -> list[str]:
    """Shortest lineage path from the nearest registered root to the asset, or []."""
    root = nearest_root(graph, asset_id, roots)
    if root is None:
        return []
    return graph.get_lineage_path(root, asset_id) or []


# --------------------------------------------------------------------------
# the propagated detector
# --------------------------------------------------------------------------
def _rule(rule_id, severity, message):
    return {"rule_id": rule_id, "severity": severity, "message": message}


def detect_propagated(graph: LineageGraph, roots: dict, operation: dict, *,
                      observation_status: str | None = None, columns=None, flags: dict | None = None,
                      access: dict | None = None) -> dict:
    """Check an operation's declared purpose against the policy inherited by its inputs.

    observation_status: observed_complete | observed_failed | missing | declared_only |
    ambiguous | None (not checked). Unknown or unobserved evidence never yields PASS.
    access: {"columns": [...], "whole_frame": bool} recorded while the operation ran, or None when
    access was not recorded. Columns read but not declared (fields_used or the target) are reported.
    """
    fl = dict(DEFAULT_FLAGS)
    fl.update(flags or {})
    op_id = operation["operation_id"]
    out = operation["output_asset"]
    purpose = (operation.get("operation_purpose") or "").strip()
    term = normalize(purpose)
    fields = list(operation.get("fields_used") or [])
    inputs = list(operation.get("inputs") or [])
    if not inputs and out in graph.g:
        inputs = sorted(graph.g.predecessors(out))
    if fl["use_observation"] is False:
        observation_status = None

    store = build_taints(graph, roots, observation_aware=fl["use_observation"], lineage_aware=fl["use_lineage"])
    # An input with no record is a contributor we cannot see. It is reported and never silently dropped.
    missing_inputs = sorted(i for i in inputs if store.get(i) is None)
    if fl["use_taint"]:
        recs = [r for r in (store.get(i) for i in inputs) if r is not None]
        inherited = combine(f"{out}::inherited", recs, creating_operation=op_id,
                            lineage_source="observed", parent_ids=inputs)
    else:
        root = next((r for r in (nearest_root(graph, i, roots) for i in inputs) if r), None)
        rec = store.get(root) if root else None
        inherited = rec if rec is not None else combine(f"{out}::inherited", [], parent_ids=inputs)

    rules: list[dict] = []
    fail_class = warn_class = False
    restrictive = None
    if not term:
        rules.append(_rule("R3_MISSING_PURPOSE", "WARN",
                           "No operation purpose was declared, so it cannot be checked against the inherited policy."))
        warn_class = True
    elif term in inherited.forbidden:
        hits = restrictive_sources(inherited, term)
        src = hits[0][0] if hits else None
        path = graph.get_lineage_path(src, out) if (src and out in graph.g) else []
        restrictive = {"source": src, "policy_hash": hits[0][1] if hits else None,
                       "path": path or [], "candidates": [s for s, _ in hits]}
        if src is not None and src not in inputs:
            rules.append(_rule("R1P_INHERITED_FORBIDDEN", "FAIL",
                               f"The purpose '{purpose}' is forbidden by the policy of '{src}', which this output "
                               "inherits through its lineage, not by the immediate input."))
        else:
            rules.append(_rule("R1_FORBIDDEN_PURPOSE", "FAIL",
                               f"The purpose '{purpose}' is listed as forbidden for the input data."))
        fail_class = True
    elif forbidden_keyword_hit(purpose, list(inherited.keywords)):
        kw = forbidden_keyword_hit(purpose, list(inherited.keywords))
        rules.append(_rule("R1B_FORBIDDEN_KEYWORD", "FAIL",
                           f"The purpose '{purpose}' contains the forbidden keyword '{kw}'."))
        fail_class = True
    elif term in inherited.allowed:
        rules.append(_rule("R2_ALLOWED_PURPOSE", "PASS",
                           f"The purpose '{purpose}' matches an approved use of every input."))
    else:
        rules.append(_rule("R3_UNRECOGNIZED_PURPOSE", "WARN",
                           f"The purpose '{purpose}' is not an approved use of every input, and it is not forbidden."))
        warn_class = True

    target = declared_target(operation)
    checked = fields + ([target] if target and target not in fields else [])
    if fl["use_fields"]:
        restricted = set(inherited.restricted)
        used = [f for f in checked if f in restricted]
        if used:
            if inherited.field_decision == "FAIL":
                rules.append(_rule("R4_RESTRICTED_FIELD", "FAIL", f"Restricted fields used: {used}."))
                fail_class = True
            else:
                rules.append(_rule("R4_RESTRICTED_FIELD", "WARN", f"Restricted fields used: {used}."))
                warn_class = True
        if columns is not None:
            unknown_fields = [f for f in checked if f not in set(columns)]
            if unknown_fields:
                rules.append(_rule("R5_UNKNOWN_FIELD", "WARN",
                                   f"Fields not found in the data: {unknown_fields}."))
                warn_class = True

    undeclared: list = []
    if fl["use_fields"] and access is not None:
        declared = set(fields) | ({target} if target else set())
        undeclared = sorted(set(access.get("columns", [])) - declared)
        restricted_hit = sorted(set(undeclared) & set(inherited.restricted))
        if restricted_hit:
            sev = "FAIL" if inherited.field_decision == "FAIL" else "WARN"
            rules.append(_rule("R12_UNDECLARED_RESTRICTED_FIELD", sev,
                               f"The code read restricted fields it did not declare: {restricted_hit}."))
            fail_class = fail_class or sev == "FAIL"
            warn_class = warn_class or sev == "WARN"
        elif undeclared:
            rules.append(_rule("R12_UNDECLARED_FIELD", "WARN",
                               f"The code read fields it did not declare: {undeclared}."))
            warn_class = True
        if access.get("whole_frame"):
            rules.append(_rule("R13_UNTRACKED_ACCESS", "WARN",
                               "The operation used whole-table access, so the columns it read cannot be fully recorded."))
            warn_class = True

    if inherited.unknown:
        unknown_inputs = sorted(i for i in inputs if store.get(i) is None or store.get(i).unknown)
        named = f" Unknown inputs: {unknown_inputs}." if unknown_inputs else ""
        rules.append(_rule("R6_MISSING_LINEAGE", "WARN",
                           "Lineage to the registered datasets is missing or unknown, so inherited restrictions "
                           "cannot be verified. This is not treated as permission." + named))
        warn_class = True
    if missing_inputs:
        rules.append(_rule("R6_MISSING_LINEAGE", "WARN",
                           f"No lineage record exists for the inputs {missing_inputs}. Their restrictions are "
                           "unknown, so the other inputs alone cannot justify PASS."))
        warn_class = True

    if operation.get("kind") not in KNOWN_KINDS:
        rules.append(_rule("R9_UNKNOWN_OPERATION", "WARN",
                           "The operation type is unknown to this prototype, so its behaviour cannot be checked."))
        warn_class = True

    st = observation_status
    if st in ("observed_failed", "observed_incomplete"):
        rules.append(_rule("R11_FAILED_OBSERVATION", "WARN",
                           f"The runtime observation for this operation is '{st}'; the output cannot be confirmed."))
        warn_class = True
    elif st == "ambiguous":
        rules.append(_rule("R9_UNKNOWN_OPERATION", "WARN",
                           "The runtime observation matches more than one operation or is low confidence. "
                           "No candidate was chosen; a human must confirm the link."))
        warn_class = True
    elif st in ("missing", "declared_only"):
        rules.append(_rule("R10_UNOBSERVED_OUTPUT", "WARN",
                           "No runtime observation confirms this output; it is declared-only or missing."))
        warn_class = True
    elif st == "observed_complete" and fl["use_observation"] and inherited.lineage_source != "observed":
        rules.append(_rule("R10_UNOBSERVED_OUTPUT", "WARN",
                           "This operation was observed, but an input's lineage is only declared, not observed."))
        warn_class = True

    decision = max((r["severity"] for r in rules), key=SEVERITY.get, default="PASS")
    primary = next((r for r in rules if r["severity"] == decision), rules[0] if rules else None)
    classification = "INCOMPATIBLE" if fail_class else ("UNCLEAR" if warn_class else "COMPATIBLE")
    extras = [r["message"] for r in rules if r is not primary and r["severity"] != "PASS"]
    reason = (primary["message"] if primary else "No rule applied.") + (" " + " ".join(extras) if extras else "")

    if inherited.unknown:
        quality = "missing"
    elif inherited.lineage_source == "observed" and st == "observed_complete":
        quality = "observed"
    else:
        quality = "declared"

    if classification != "COMPATIBLE" and out in graph.g:
        affected = graph.get_affected_assets(op_id) or [out] + graph.get_downstream_assets(out)
    elif classification != "COMPATIBLE":
        affected = [out]
    else:
        affected = []

    return {
        "finding_id": f"F-{op_id}",
        "approach": "propagated",
        "operation_id": op_id,
        "dataset_ids": list(inherited.origin_datasets),
        "operation_purpose": purpose or None,
        "fields_used": fields,
        "inputs": inputs,
        "output_asset": out,
        "classification": classification,
        "decision": decision,
        "triggered_rule": primary["rule_id"] if primary else None,
        "rules": rules,
        "reason": reason,
        "restrictive_ancestor": restrictive,
        "policy_path": (restrictive or {}).get("path", []) if restrictive else [],
        "policy_versions": [list(p) for p in inherited.policy_versions],
        "inherited_record_hash": inherited.record_hash(),
        "lineage_source": inherited.lineage_source,
        "observation_status": observation_status,
        "evidence_quality": quality,
        "affected_assets": affected,
        "human_review_required": decision != "PASS",
        "access": access,
        "undeclared_fields": undeclared,
        "flags": fl,
    }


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

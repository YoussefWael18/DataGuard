"""Deterministic, frozen case generator for the journal-style held-out protocol.

Design rules (see docs/evaluation_protocol.md):
  * Cases are plain dictionaries. This module does NOT import the detector, the taint
    module or the runtime recorder, so truth labels cannot be copied from detector output.
  * Truth is written by construction: the family decides the expected decision, the
    restrictive ancestor, the policy path and the impact set before any detector runs.
  * Each split has its own seed. The manifest records seed, generator version, family
    list, per-case SHA-256 and split sizes, so a rerun can be checked for drift.
  * Independence: the families and rules were written by the same author as the detector.
    The final split is therefore a frozen, held-out regression set, NOT an independent test.
"""
from __future__ import annotations

import hashlib
import random

from ..core.utils import sha256_obj

GENERATOR_VERSION = "journal-gen/1.1"  # 1.0 = before the inherited_second_input family was added (see docs/EVALUATION.md)
SPLIT_SEEDS = {"dev": 1101, "validation": 2202, "final_heldout": 3303}
SPLIT_SIZES = {"dev": 8, "validation": 8, "final_heldout": 24}
ALLOWED = ["support reporting", "service quality monitoring", "model evaluation"]
FORBIDDEN = ["marketing campaign targeting", "credit scoring"]
KEYWORD = "targeting"
FAMILIES = [
    "compatible_direct", "forbidden_direct", "inherited_forbidden", "missing_lineage", "declared_only",
    "unknown_operation", "failed_observation", "ambiguous_observation", "unrecognised_purpose",
    "restricted_field", "keyword_forbidden", "wording_drift", "branch_isolation", "revocation_replay",
    # added after the v1.0 archive run: the restricted root is the SECOND input, so a
    # nearest-root-of-first-input check misses it. See docs/evaluation_protocol.md, change log.
    "inherited_second_input",
]
# Families whose truth is generated as a subtype (drift / restricted-field decision) get extra variety.
NOT_RUN = {"sql_ambiguity": "NOT RUN: no SQL parser or SQL operations are implemented in this prototype."}


def _root(ds: str, *, allowed=(), forbidden=(), keywords=(), restricted=(), decision="WARN",
          version="1", registered="observed") -> dict:
    return {
        "manifest": {"dataset_id": ds, "allowed_uses": [], "forbidden_uses": []},
        "policy": {"policy_version": version, "allowed_uses_extra": list(allowed),
                   "forbidden_uses_extra": list(forbidden), "forbidden_keywords": list(keywords),
                   "restricted_fields": list(restricted), "field_violation_decision": decision, "aliases": {}},
        "registered_source": registered,
    }


def _case(family: str, split: str, idx: int, **parts) -> dict:
    case = {"case_id": f"{family}-{split}-{idx:03d}", "family": family, "stratum": family, "split": split}
    case.update(parts)
    return case


def _op(op_id, out, purpose, inputs, *, kind="report", fields=("a",), downstream=()):
    return {"operation_id": op_id, "kind": kind, "output_asset": out, "operation_purpose": purpose,
            "inputs": list(inputs), "fields_used": list(fields), "downstream": list(downstream)}


def _edge(s, t, op, kind="observed"):
    return {"source": s, "target": t, "operation_id": op, "source_kind": kind}


def _node(aid, op):
    return {"id": aid, "operation_id": op, "type": "asset", "description": aid}


def _truth(decision, classification, ancestor=None, path=(), impact=(), newly=None):
    return {"decision": decision, "classification": classification, "ancestor": ancestor,
            "path": list(path), "impact": sorted(impact), "newly_incompatible": newly}


def _build(family: str, rng: random.Random, split: str, idx: int) -> dict:
    ds = f"ds_{family}_{split}_{idx}"
    purpose = rng.choice(ALLOWED)
    cols = ["a", "b", "c"]
    if family == "compatible_direct":
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED)},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1"), _node("dash", "op1")],
                     edges=[_edge(ds, "out", "op1"), _edge("out", "dash", "op1")],
                     operation=_op("op1", "out", purpose, [ds], downstream=["dash"]),
                     truth=_truth("PASS", "COMPATIBLE"))
    if family == "forbidden_direct":
        forb = rng.choice(FORBIDDEN)
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED, forbidden=[forb])},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1"), _node("dash", "op1")],
                     edges=[_edge(ds, "out", "op1"), _edge("out", "dash", "op1")],
                     operation=_op("op1", "out", forb, [ds], downstream=["dash"]),
                     truth=_truth("FAIL", "INCOMPATIBLE", ancestor=ds, path=[ds, "out"], impact=["out", "dash"]))
    if family in ("inherited_forbidden", "inherited_second_input"):
        forb = rng.choice(FORBIDDEN)
        r_ok, r_bad = f"{ds}_ok", f"{ds}_bad"
        # inherited_forbidden lists the derived input first; inherited_second_input lists the clean root first.
        inputs = ["m", r_ok] if family == "inherited_forbidden" else [r_ok, "m"]
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={r_ok: _root(r_ok, allowed=ALLOWED), r_bad: _root(r_bad, allowed=ALLOWED, forbidden=[forb])},
                     nodes=[_node(r_ok, "register_dataset"), _node(r_bad, "register_dataset"),
                            _node("m", "opM"), _node("x", "opX")],
                     edges=[_edge(r_bad, "m", "opM"), _edge("m", "x", "opX"), _edge(r_ok, "x", "opX")],
                     operation=_op("opX", "x", forb, inputs),
                     truth=_truth("FAIL", "INCOMPATIBLE", ancestor=r_bad, path=[r_bad, "m", "x"], impact=["x"]))
    if family == "missing_lineage":
        return _case(family, split, idx, columns=cols, observation_status="missing",
                     roots={ds: _root(ds, allowed=ALLOWED)},
                     nodes=[_node(ds, "register_dataset"), _node("orphan", "op1")], edges=[],
                     operation=_op("op1", "orphan", purpose, []),
                     truth=_truth("WARN", "UNCLEAR", impact=["orphan"]))
    if family == "declared_only":
        return _case(family, split, idx, columns=cols, observation_status="declared_only",
                     roots={ds: _root(ds, allowed=ALLOWED, registered="declared")},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1", kind="declared")],
                     operation=_op("op1", "out", purpose, [ds]),
                     truth=_truth("WARN", "UNCLEAR", impact=["out"]))
    if family == "unknown_operation":
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED)},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1")],
                     operation=_op("op1", "out", purpose, [ds], kind=rng.choice(["weird", "transform", "export_v2"])),
                     truth=_truth("WARN", "UNCLEAR", impact=["out"]))
    if family in ("failed_observation", "ambiguous_observation"):
        st = "observed_failed" if family == "failed_observation" else "ambiguous"
        return _case(family, split, idx, columns=cols, observation_status=st,
                     roots={ds: _root(ds, allowed=ALLOWED)},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1")],
                     operation=_op("op1", "out", purpose, [ds]),
                     truth=_truth("WARN", "UNCLEAR", impact=["out"]))
    if family == "unrecognised_purpose":
        novel = rng.choice(["exploratory analytics", "ad hoc research", "partner benchmarking"])
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED)},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1")],
                     operation=_op("op1", "out", novel, [ds]),
                     truth=_truth("WARN", "UNCLEAR", impact=["out"]))
    if family == "restricted_field":
        decision = rng.choice(["FAIL", "WARN"])
        truth_dec = decision
        cls = "INCOMPATIBLE" if decision == "FAIL" else "UNCLEAR"
        return _case(family, split, idx, columns=cols + ["email"], observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED, restricted=["email"], decision=decision)},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1")],
                     operation=_op("op1", "out", purpose, [ds], fields=["a", "email"]),
                     truth=_truth(truth_dec, cls, impact=["out"] if cls != "COMPATIBLE" else []))
    if family == "keyword_forbidden":
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED, keywords=[KEYWORD])},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1")],
                     operation=_op("op1", "out", f"{KEYWORD} segments for {purpose}", [ds]),
                     truth=_truth("FAIL", "INCOMPATIBLE", ancestor=None, path=[], impact=["out"]))
    if family == "wording_drift":
        if rng.random() < 0.5:  # case and spacing only: must normalise to the approved use
            label, truth = "  " + purpose.upper().replace(" ", "   ") + " ", _truth("PASS", "COMPATIBLE")
        else:  # a synonym that is not in the approved list: must not be silently allowed
            label, truth = "service performance reporting", _truth("WARN", "UNCLEAR", impact=["out"])
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED)},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1")],
                     operation=_op("op1", "out", label, [ds]), truth=truth)
    if family == "branch_isolation":
        r_ok, r_bad = f"{ds}_ok", f"{ds}_restricted"
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={r_ok: _root(r_ok, allowed=ALLOWED),
                            r_bad: _root(r_bad, allowed=ALLOWED, forbidden=[purpose])},
                     nodes=[_node(r_ok, "register_dataset"), _node(r_bad, "register_dataset"),
                            _node("sib", "opS"), _node("x", "opX")],
                     edges=[_edge(r_bad, "sib", "opS"), _edge(r_ok, "x", "opX")],
                     operation=_op("opX", "x", purpose, [r_ok]),
                     truth=_truth("PASS", "COMPATIBLE"))
    if family == "revocation_replay":
        return _case(family, split, idx, columns=cols, observation_status="observed_complete",
                     roots={ds: _root(ds, allowed=ALLOWED, version="1")},
                     roots_after={ds: _root(ds, allowed=[], forbidden=[purpose], version="2")},
                     nodes=[_node(ds, "register_dataset"), _node("out", "op1")],
                     edges=[_edge(ds, "out", "op1")],
                     operation=_op("op1", "out", purpose, [ds]),
                     truth=_truth("FAIL", "INCOMPATIBLE", ancestor=ds, path=[ds, "out"], impact=["out"], newly=True))
    raise ValueError(f"unknown family {family}")


def generate_split(split: str) -> list[dict]:
    """All cases for one split. Deterministic for a given split seed."""
    if split not in SPLIT_SEEDS:
        raise ValueError(f"unknown split {split}")
    cases = []
    per_family = SPLIT_SIZES[split]
    for fi, family in enumerate(FAMILIES):
        rng = random.Random(f"{SPLIT_SEEDS[split]}-{family}")  # seed excludes the version label: seeds stay fixed
        for i in range(per_family):
            cases.append(_build(family, rng, split, i))
    for c in cases:
        c.setdefault("roots_after", c["roots"])
        c["case_sha256"] = sha256_obj({k: v for k, v in c.items() if k != "case_sha256"})
    return cases


def build_manifest() -> dict:
    """Frozen manifest: seeds, generator version, families, per-case hashes and split sizes."""
    splits = {}
    for split in SPLIT_SEEDS:
        cases = generate_split(split)
        splits[split] = {
            "seed": SPLIT_SEEDS[split], "cases": len(cases),
            "families": {f: sum(1 for c in cases if c["family"] == f) for f in FAMILIES},
            "case_sha256": [c["case_sha256"] for c in cases],
            "split_sha256": sha256_obj([c["case_sha256"] for c in cases]),
        }
    return {
        "generator_version": GENERATOR_VERSION,
        "truth_source": "construction (family rules); not detector output",
        "independence": ("NOT independent: the families and rules were written by the same author as the detector. "
                         "final_heldout is a frozen regression set and must not be reported as an independent test."),
        "families": FAMILIES,
        "not_run": NOT_RUN,
        "splits": splits,
        "manifest_sha256": None,
    }


def manifest_digest(manifest: dict) -> str:
    core = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    return hashlib.sha256(repr(sha256_obj(core)).encode()).hexdigest()

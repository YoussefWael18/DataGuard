"""Scenario protocol for DataGuard decisions (Stage 6, scenario-gen/1.0).

Every case is generated from a family specification. The expected decision is written by that
specification BEFORE the pipeline runs. The pipeline's output is compared with it afterwards and is
never used to set it. Cases run through the real run_pipeline on real rows from the two shipped
datasets (customer support and penguins), sampled with the case's own seed.

Splits and their status:
  development  seed 5501  debugging only. Results are never reported as evaluation evidence.
  heldout      seed 6602  generated once, hash recorded in the protocol, evaluated once for the release.
  regression   the historical journal splits (journal-gen/1.1), reported as regression only.
  independent  NOT OBTAINED. The cases here are written by the author of the rules.

The families below cover the decision-level scenarios in the V4 brief. Evidence, retention,
input-type and model-uncertainty scenarios are covered by their own checks in scenario_checks.py.
"""
from __future__ import annotations

import copy
import hashlib
import json
import random
from pathlib import Path

import pandas as pd

from .utils import sha256_obj

GENERATOR_VERSION = "scenario-gen/1.0"
SPLIT_SEEDS = {"development": 5501, "heldout": 6602}
CASES_PER_FAMILY = {"development": 4, "heldout": 10}
ROOT = Path(__file__).resolve().parent.parent

# family -> (expected decision, short description). The expectation is part of the specification.
FAMILIES = {
    "valid_use": ("PASS", "allowed purpose, unrestricted fields, known provenance, lineage present"),
    "unauthorized_purpose": ("FAIL", "purpose is a forbidden use from the manifest"),
    "keyword_forbidden": ("FAIL", "purpose contains a forbidden keyword but matches no listed use"),
    "conflicting_policies": ("FAIL", "purpose contains an allowed alias and a forbidden use; forbidden wins"),
    "sensitive_exposure": ("WARN", "allowed purpose but a restricted field is used (policy severity WARN)"),
    "missing_governance": ("WARN", "allowed purpose but the dataset source is unknown"),
    "invalid_schema": ("WARN", "operation names a column that the dataset does not have"),
    "schema_change": ("WARN", "dataset columns differ from the registered columns"),
    "ambiguous_purpose": ("WARN", "purpose is not recognised by any policy alias"),
    "missing_purpose": ("WARN", "purpose field is empty"),
    "dataset_mismatch": ("FAIL", "operation names a different dataset_id from the manifest"),
}
# Sampling rows is part of the case, so the same seed gives the same rows on every machine.
DATASETS = {
    "customer_support": ROOT / "data" / "raw" / "customer_support_data.csv",
    "penguins": ROOT / "data" / "penguins" / "penguins.csv",
}


def _bundle(name: str) -> dict:
    from .manifest import load_bundle
    return load_bundle(ROOT / "config" / "bundles" / name)


def _base_op(manifest, purpose, fields, dataset_id=None, output="scenario_out") -> dict:
    return {"operation_id": "scenario_op", "dataset_id": dataset_id or manifest["dataset_id"],
            "kind": "report", "operation_purpose": purpose, "fields_used": list(fields),
            "output_asset": output, "feature_asset": "scenario_features", "downstream_chain": []}


def _choose_fields(rng, columns, k):
    return sorted(rng.sample(list(columns), k=min(k, len(columns))))


def build_case(family: str, bundle_name: str, split: str, idx: int) -> dict:
    """Build one case. Only the specification above and the seeded RNG decide its content."""
    if family not in FAMILIES:
        raise KeyError(f"unknown family {family!r}")
    seed_text = f"{GENERATOR_VERSION}|{SPLIT_SEEDS[split]}|{family}|{bundle_name}|{idx}"
    rng = random.Random(int(hashlib.sha256(seed_text.encode()).hexdigest()[:12], 16))
    b = _bundle(bundle_name)
    manifest = copy.deepcopy(b["manifest"])
    policy = copy.deepcopy(b["policy"])
    allowed = list(manifest["allowed_uses"])
    forbidden = list(manifest["forbidden_uses"])
    restricted = list(policy.get("restricted_fields") or [])
    sensible = [c for c in _columns(bundle_name) if c not in restricted]
    fields = _choose_fields(rng, sensible, rng.randint(1, min(3, len(sensible))))
    use = rng.choice(allowed)
    registered = None
    op_dataset = None
    if family == "valid_use":
        purpose = use
    elif family == "unauthorized_purpose":
        purpose = rng.choice(forbidden)
    elif family == "keyword_forbidden":
        purpose = f"targeting people for {rng.choice(['offers', 'messages', 'promotions'])} {idx}"
        policy["forbidden_keywords"] = sorted(set(policy.get("forbidden_keywords") or []) | {"targeting"})
    elif family == "conflicting_policies":
        purpose = f"{use} and {rng.choice(forbidden)}"
    elif family == "sensitive_exposure":
        purpose = use
        fields = sorted(set(fields) | {rng.choice(restricted)})
    elif family == "missing_governance":
        purpose = use
        manifest["source"] = "unknown"
    elif family == "invalid_schema":
        purpose = use
        fields = sorted(set(fields) | {f"nonexistent_field_{idx}"})
    elif family == "schema_change":
        purpose = use
        registered = _columns(bundle_name) + [f"extra_column_{idx}"]
    elif family == "ambiguous_purpose":
        purpose = f"improve things in general, round {idx}"
    elif family == "missing_purpose":
        purpose = ""
    elif family == "dataset_mismatch":
        purpose = use
        op_dataset = f"other_dataset_{idx}"
    op = _base_op(manifest, purpose, fields, dataset_id=op_dataset)
    sample_rows = _sample_rows(bundle_name, rng, 80)
    return {
        "case_id": f"{family}-{bundle_name}-{split}-{idx:03d}", "family": family, "stratum": family,
        "bundle": bundle_name, "split": split, "seed_material_sha256": hashlib.sha256(seed_text.encode()).hexdigest(),
        "expected_decision": FAMILIES[family][0], "specification": FAMILIES[family][1],
        "manifest": manifest, "policy": policy, "operation": op, "registered_columns": registered,
        "sample_rows": sample_rows,
    }


_COLS: dict[str, list[str]] = {}


def _columns(bundle_name: str) -> list[str]:
    if bundle_name not in _COLS:
        _COLS[bundle_name] = list(pd.read_csv(DATASETS[bundle_name], nrows=1).columns)
    return _COLS[bundle_name]


def _sample_rows(bundle_name: str, rng: random.Random, n: int) -> list[int]:
    total = len(pd.read_csv(DATASETS[bundle_name], usecols=[0]))
    return sorted(rng.sample(range(total), k=min(n, total)))


def materialise(case: dict, workdir: Path) -> Path:
    """Write the case's sampled rows to a CSV in workdir. Returns the path."""
    df = pd.read_csv(DATASETS[case["bundle"]])
    path = Path(workdir) / f"{case['case_id']}.csv"
    df.iloc[case["sample_rows"]].to_csv(path, index=False)
    return path


def applicable(family: str, bundle_name: str) -> bool:
    """sensitive_exposure needs a restricted field. The penguins bundle declares none, so the family is
    not applicable there. It is recorded as not applicable rather than given an invented field."""
    if family == "sensitive_exposure":
        return bool((_bundle(bundle_name)["policy"].get("restricted_fields")) or [])
    return True


def generate(split: str, families=None, bundles=("customer_support", "penguins")) -> list[dict]:
    families = list(families or FAMILIES)
    cases = []
    for bundle in bundles:
        for family in families:
            if not applicable(family, bundle):
                continue
            for i in range(CASES_PER_FAMILY[split]):
                cases.append(build_case(family, bundle, split, i))
    return cases


def manifest_for(split: str) -> dict:
    cases = generate(split)
    digests = [sha256_obj({k: c[k] for k in ("case_id", "expected_decision", "manifest", "policy",
                                            "operation", "registered_columns", "sample_rows")}) for c in cases]
    return {"generator_version": GENERATOR_VERSION, "split": split, "seed": SPLIT_SEEDS[split],
            "cases": len(cases), "families": sorted(FAMILIES), "bundles": ["customer_support", "penguins"],
            "not_applicable": {"sensitive_exposure": ["penguins"]},
            "case_sha256": digests, "split_sha256": sha256_obj(digests),
            "expected_counts": pd.Series([c["expected_decision"] for c in cases]).value_counts().to_dict()}


def write_manifest(split: str, out_dir) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"scenario_manifest_{split}.json"
    path.write_text(json.dumps(manifest_for(split), indent=2, sort_keys=True), encoding="utf-8")
    return path

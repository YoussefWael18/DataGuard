"""Effective policy of one dataset: canonical form, hash and version diff."""
from __future__ import annotations

from ..core.utils import sha256_obj, sha256_text
from ..policy.policy import effective_uses, normalize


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

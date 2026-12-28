"""Policy loading and the simple text matching used by the detector."""
from __future__ import annotations

import copy
import re
from pathlib import Path

from ..policy.manifest import load_yaml

_TOKEN = re.compile(r"[a-z0-9]+")

DEFAULT_POLICY = {
    "policy_version": "0",
    "allowed_uses_extra": [],
    "forbidden_uses_extra": [],
    "removed_allowed_uses": [],
    "aliases": {"allowed": {}, "forbidden": {}},
    "forbidden_keywords": [],
    "restricted_fields": [],
    "field_violation_decision": "WARN",
}


class PolicyError(ValueError):
    pass


def _stem(token: str) -> str:
    """Tiny plural folding so 'times' == 'time' and 'analytics' == 'analytic'."""
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokens(text) -> list[str]:
    return [_stem(t) for t in _TOKEN.findall(str(text).lower())]


def normalize(text) -> str:
    return " ".join(tokens(text))


def load_policy(path) -> dict:
    raw = load_yaml(Path(path))
    policy = copy.deepcopy(DEFAULT_POLICY)
    policy.update(raw)
    policy["policy_version"] = str(policy["policy_version"])
    policy["aliases"] = {
        "allowed": dict((raw.get("aliases") or {}).get("allowed") or {}),
        "forbidden": dict((raw.get("aliases") or {}).get("forbidden") or {}),
    }
    if policy["field_violation_decision"] not in ("WARN", "FAIL"):
        raise PolicyError("field_violation_decision must be WARN or FAIL")
    return policy


def merge_policy(policy: dict, override: dict | None) -> dict:
    """Return a copy of policy with the override applied (models a policy change)."""
    merged = copy.deepcopy(policy)
    for key, value in (override or {}).items():
        merged[key] = copy.deepcopy(value)
    return merged


def effective_uses(manifest: dict, policy: dict) -> tuple[list[str], list[str]]:
    removed = {normalize(u) for u in policy.get("removed_allowed_uses", [])}
    allowed = [u for u in list(manifest["allowed_uses"]) + list(policy.get("allowed_uses_extra", []))
               if normalize(u) not in removed]
    forbidden = list(manifest["forbidden_uses"]) + list(policy.get("forbidden_uses_extra", []))
    return allowed, forbidden


def build_use_index(uses: list[str], aliases: dict) -> dict[str, tuple[str, str]]:
    """normalised text -> (use, 'exact' | 'alias'). Exact wins over alias."""
    index: dict[str, tuple[str, str]] = {}
    for use in uses:
        index[normalize(use)] = (use, "exact")
    for use in uses:
        for alias in aliases.get(use, []):
            index.setdefault(normalize(alias), (use, "alias"))
    return index


def forbidden_keyword_hit(purpose: str, keywords: list[str]) -> str | None:
    words = tokens(purpose)
    for keyword in keywords:
        kw = tokens(keyword)
        if not kw:
            continue
        for i in range(len(words) - len(kw) + 1):
            if all(w == k or (len(k) >= 5 and w.startswith(k)) for w, k in zip(words[i:i + len(kw)], kw)):
                return keyword
    return None


def similarity(a: str, b: str) -> float:
    """Jaccard similarity of normalised tokens (suggestion only, never a decision)."""
    sa, sb = set(tokens(a)), set(tokens(b))
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0

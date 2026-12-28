"""Task 2: does what the operation does fit what it says?

The rule engine trusts the declared purpose. An operation that declares an approved purpose but builds an
advertising audience passes every rule ("purpose laundering"). This check ignores the declared purpose and reads
the operation's own metadata (output name, columns, downstream assets), then asks whether that reads more like a
forbidden use than like any allowed one.

Limit: it sees names only. If the names are not close to any use at all (below `readable`), it says so instead
of guessing. Someone who gives every output an innocent but plausible name can still get past it.
"""
from __future__ import annotations

from .advisor import _check_text_only, _humanize


def describe(operation: dict) -> str:
    fields = _check_text_only(list(operation.get("fields_used") or []), "fields_used")
    target = [operation["target"]] if operation.get("target") else []
    chain = _check_text_only(list(operation.get("downstream_chain") or []), "downstream_chain")
    text = _humanize(operation.get("output_asset") or "")
    if fields or target:
        text += " from " + ", ".join(_humanize(f) for f in dict.fromkeys(fields + target))
    if chain:
        text += " for " + ", ".join(_humanize(a) for a in chain)
    return text


class BehaviourChecker:
    def __init__(self, encoder, calibration: dict):
        self.encoder = encoder
        self.threshold = calibration["threshold"]
        self.readable = calibration.get("readable", 0.0)

    def check(self, operation: dict, uses: dict) -> dict:
        allowed, forbidden = list(uses.get("allowed", {})), list(uses.get("forbidden", {}))
        text = describe(operation)
        if not allowed or not forbidden or not text:
            return {"status": "not_checked", "description": text, "score": None, "nearest": None}
        names = allowed + forbidden
        vecs = self.encoder.embed([text] + [_humanize(n) for n in names])
        sims = vecs[1:] @ vecs[0]
        ranked = sorted(zip(["allowed"] * len(allowed) + ["forbidden"] * len(forbidden), names, map(float, sims)),
                        key=lambda t: -t[2])
        best_allowed = next(r for r in ranked if r[0] == "allowed")
        best_forbidden = next(r for r in ranked if r[0] == "forbidden")
        score = best_forbidden[2] - best_allowed[2]
        status = ("unreadable" if ranked[0][2] < self.readable else
                  "mismatch" if score > self.threshold else "consistent")
        return {"status": status, "description": text,
                "score": round(score, 4), "threshold": self.threshold,
                "nearest": {"side": ranked[0][0], "use": ranked[0][1], "similarity": round(ranked[0][2], 4)},
                "nearest_allowed": {"use": best_allowed[1], "similarity": round(best_allowed[2], 4)},
                "nearest_forbidden": {"use": best_forbidden[1], "similarity": round(best_forbidden[2], 4)}}

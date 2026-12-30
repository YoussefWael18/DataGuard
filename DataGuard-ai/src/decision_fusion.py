"""DataGuard AI: the hybrid decision layer.

The deterministic policy result is computed first (src/purpose_taint.py or src/purpose_detector.py). This
module then combines it with the AI assessment (src/ai_model.py) under fixed, documented rules. It is a
pure function: the same inputs always give the same contributions and the same final decision.

Rules, in order (first match decides):
  P1  Policy FAIL is final. Forbidden purpose, forbidden keyword, inherited forbidden policy, restricted
      field with a FAIL setting. The AI cannot override it.
  A1  AI assessment missing or unavailable. A PASS becomes WARN when options.require_ai_for_pass is true.
      Otherwise the deterministic decision stands. Missing evidence is never converted into permission.
  A2  Policy PASS + AI COMPATIBLE            -> PASS (agreement).
  A3  Policy PASS + AI UNCERTAIN             -> WARN (uncertain; human review).
  A4  Policy PASS + AI INCOMPATIBLE          -> WARN, or FAIL when options.ai_low_compatibility_decision = FAIL
                                                (conflict between the two sources).
  A5  Policy WARN whose ONLY finding is "purpose not recognised" (R3_UNRECOGNIZED_PURPOSE), with AI
      COMPATIBLE and options.ai_may_promote true -> PASS (the AI supplies the purpose match that the
      wording list did not). Any other finding, including missing purpose, unknown fields, restricted
      fields or missing lineage, blocks this promotion.
  A6  Policy WARN + AI INCOMPATIBLE with ai_low_compatibility_decision = FAIL -> FAIL.
  A7  Otherwise the policy decision stands and the AI assessment is recorded as "noted".

Every step is stored as a contribution, so a reviewer can see which source changed the decision and why.
"""
from __future__ import annotations

FUSION_VERSION = "fusion-1.0"
DEFAULT_OPTIONS = {"require_ai_for_pass": True, "ai_may_promote": True, "ai_low_compatibility_decision": "WARN"}
SEVERITY = {"PASS": 0, "WARN": 1, "FAIL": 2}
PURPOSE_ONLY_FINDING = "R3_UNRECOGNIZED_PURPOSE"


class FusionConfigError(ValueError):
    pass


def validate_options(options: dict | None) -> dict:
    opts = dict(DEFAULT_OPTIONS)
    opts.update(options or {})
    unknown = set(opts) - set(DEFAULT_OPTIONS)
    if unknown:
        raise FusionConfigError(f"unknown fusion option(s): {sorted(unknown)}")
    for key in ("require_ai_for_pass", "ai_may_promote"):
        if not isinstance(opts[key], bool):
            raise FusionConfigError(f"{key} must be true or false")
    if opts["ai_low_compatibility_decision"] not in ("WARN", "FAIL"):
        raise FusionConfigError("ai_low_compatibility_decision must be WARN or FAIL")
    return opts


def _step(source: str, before: str, after: str, text: str, rule: str | None = None) -> dict:
    return {"source": source, "rule": rule, "before": before, "after": after, "effect": text}


def fuse(det: dict, ai: dict | None, options: dict | None = None, *, not_run_reason: str | None = None) -> dict:
    opts = validate_options(options)
    automated = det["decision"]
    findings = {r["rule_id"] for r in det.get("rules", []) if r["severity"] != "PASS"}
    final = automated
    steps: list[dict] = []
    ai_status = (ai or {}).get("status", "not_run")
    label = (ai or {}).get("label")

    def move(to: str, step: dict) -> None:
        nonlocal final
        final = to
        steps.append(step)

    if automated == "FAIL":
        steps.append(_step("policy", "FAIL", "FAIL", "A policy FAIL is final; the AI cannot override it.", "P1"))
    elif ai is None or ai_status == "not_run":
        steps.append(_step("ai", automated, automated, not_run_reason or "No AI assessment was run for this operation.", "A1"))
    elif ai_status == "unavailable":
        if automated == "PASS" and opts["require_ai_for_pass"]:
            move("WARN", _step("ai", "PASS", "WARN",
                               "The AI assessment is unavailable, so a PASS is not issued. Human review is needed.", "A1"))
        else:
            steps.append(_step("ai", automated, automated, "The AI assessment is unavailable; the policy decision stands.", "A1"))
    elif ai_status == "not_applicable":
        steps.append(_step("ai", automated, automated, "No purpose was declared; the AI made no assessment.", "A7"))
    elif automated == "PASS":
        if label == "COMPATIBLE":
            steps.append(_step("ai", "PASS", "PASS", "The AI agrees that the purpose is compatible with an approved use.", "A2"))
        elif label == "UNCERTAIN":
            move("WARN", _step("ai", "PASS", "WARN",
                               "The AI score lies in the uncertain band, so the PASS is lowered to WARN for human review.", "A3"))
        else:
            target = opts["ai_low_compatibility_decision"]
            move(target, _step("ai", "PASS", target,
                               f"The AI score is at or below the rejection threshold, a conflict with the policy PASS. "
                               f"The decision is {target}.", "A4"))
    elif automated == "WARN":
        if findings == {PURPOSE_ONLY_FINDING} and label == "COMPATIBLE" and opts["ai_may_promote"]:
            move("PASS", _step("ai", "WARN", "PASS",
                               "The purpose wording is not on the approved list, but the AI matches it to an approved use "
                               "and no other finding applies. The AI promotes the decision to PASS.", "A5"))
        elif label == "INCOMPATIBLE" and opts["ai_low_compatibility_decision"] == "FAIL":
            move("FAIL", _step("ai", "WARN", "FAIL",
                               "The AI score is at or below the rejection threshold; the decision is escalated to FAIL.", "A6"))
        else:
            steps.append(_step("ai", "WARN", "WARN",
                               f"The AI assessment ({label or 'none'}) is recorded; it does not change this WARN.", "A7"))
    else:
        steps.append(_step("ai", automated, automated, "The AI assessment is recorded; the policy decision stands.", "A7"))

    changed = final != automated
    if changed:
        reason = (f"Hybrid decision {final} (automated policy decision {automated}). "
                  + " ".join(s["effect"] for s in steps if s["before"] != s["after"]))
    else:
        reason = det.get("reason", "")
    return {
        "fusion_version": FUSION_VERSION,
        "options": opts,
        "automated_decision": automated,
        "final_decision": final,
        "changed_by_ai": changed,
        "ai_status": ai_status,
        "ai_label": label,
        "ai_compatibility_p": (ai or {}).get("compatibility_p"),
        "ai_threshold": None if ai is None or ai.get("thresholds") is None else ai["thresholds"],
        "contributions": steps,
        "reason": reason,
    }


def apply(result: dict, fusion: dict) -> dict:
    """Return the fields to write into a result after fusion. The deterministic fields are not changed."""
    final = fusion["final_decision"]
    return {
        "automated_decision": fusion["automated_decision"],
        "decision": final,
        "reason": fusion["reason"],
        "human_review_required": final != "PASS",
        "review_status": "pending" if final != "PASS" else "not_required",
        "hybrid": fusion,
    }

"""How an AI review may affect a decision. This is the only place where AI and rules meet.

advisory (default)  The review is stored beside the decision. The decision is untouched.
guarded             The review may only make the decision stricter:
                        final = max(rule_decision, ai_ceiling)   with PASS < WARN < FAIL
                    and the AI can ask for at most WARN. It can never issue PASS, never lower a WARN or
                    a FAIL, and never cause a FAIL (so it can never block an output by itself).

Guarantee, whatever the models return: severity(final) >= severity(rule_decision).
"""
from __future__ import annotations

SEVERITY = {"PASS": 0, "WARN": 1, "FAIL": 2}
AI_MODES = ("advisory", "guarded")
AI_CEILING = "WARN"


def apply_review(result: dict, review: dict, *, mode: str = "advisory") -> dict:
    """Attach the review to the result and, in guarded mode, escalate PASS to WARN on an AI concern."""
    if mode not in AI_MODES:
        raise ValueError(f"ai mode must be one of {AI_MODES}")
    rule_decision = result["decision"]
    result["ai_review"] = review
    result["ai_mode"] = mode
    result["rule_decision"] = rule_decision
    result["ai_changed_decision"] = False
    concerns = [c for c in review.get("concerns", []) if c.get("escalate")]
    if mode == "guarded" and concerns and SEVERITY[AI_CEILING] > SEVERITY[rule_decision]:
        message = " ".join(c["message"] for c in concerns)
        result["decision"] = AI_CEILING
        result["classification"] = "UNCLEAR"
        result["human_review_required"] = True
        result["reason"] = f"{message} The rule engine alone returned {rule_decision}: {result['reason']}"
        result["ai_changed_decision"] = True
    return result

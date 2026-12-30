"""Human review records. Every review names a reviewer ID, a time and, for an accept or reject action, a reason.

Reviewer identity: the reviewer ID comes from the DATAGUARD_REVIEWER_ID environment variable, or from the
`reviewer` argument. It is a configured label, not an authenticated identity. This project does not implement
login, roles or access control, so a review record proves nothing about who actually sat at the keyboard.

A review never edits the automated decision in run.json or the evidence. It is stored beside them in review.json,
and the record says whether it confirms the automated decision or overrides it.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timezone
from pathlib import Path

from .utils import read_json, write_json

REVIEWER_ENV = "DATAGUARD_REVIEWER_ID"
UNCONFIGURED = "unconfigured-reviewer"
STATUSES = ("pending", "confirmed", "false_positive", "needs_more_info")
ACTIONS = ("accept", "reject")
REASON_MIN = 10
_ID = re.compile(r"^[A-Za-z0-9_.@-]{1,64}$")


class ReviewError(ValueError):
    pass


def reviewer_id(explicit: str | None = None) -> str:
    value = (explicit if explicit is not None else os.environ.get(REVIEWER_ENV, "")).strip() or UNCONFIGURED
    if not _ID.match(value):
        raise ReviewError("reviewer ID may contain letters, digits, '_', '.', '@' or '-' (max 64 characters)")
    return value


def record_review(run_dir, operation_id: str, *, status: str = "confirmed", note: str = "", action: str | None = None,
                  reason: str = "", reviewer: str | None = None, automated_decision: str,
                  final_decision: str | None = None) -> dict:
    """Store one review. `action` accept/reject records the reviewer's own outcome for the operation.

    source is "human_review" when the reviewer's action agrees with the automated decision (or when there is
    no action), and "human_override" when the action would move the outcome away from the automated decision.
    """
    if status not in STATUSES:
        raise ReviewError(f"status must be one of {STATUSES}")
    if action is not None and action not in ACTIONS:
        raise ReviewError("action must be accept, reject or empty")
    if action is not None and len(reason.strip()) < REASON_MIN:
        raise ReviewError(f"a reason of at least {REASON_MIN} characters is required for an accept or reject action")
    if automated_decision not in ("PASS", "WARN", "FAIL"):
        raise ReviewError("automated_decision must be PASS, WARN or FAIL")
    if action == "accept" and automated_decision == "FAIL":
        raise ReviewError("a FAIL decision cannot be accepted by review; reject it or change the input")
    path = Path(run_dir) / "review.json"
    review = read_json(path) if path.exists() else {}
    outcome = {"accept": "PASS", "reject": "FAIL"}.get(action) if action else None
    source = "human_review" if (action is None or outcome == automated_decision) else "human_override"
    review[operation_id] = {
        "status": status, "note": note.strip(), "action": action, "reason": reason.strip(),
        "reviewer_id": reviewer_id(reviewer), "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "automated_decision": automated_decision, "reviewer_outcome": outcome,
        "final_decision": final_decision or automated_decision, "source": source,
        "authentication": "none (configured label only)",
    }
    write_json(path, review)
    return review[operation_id]

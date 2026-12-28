"""Audit mode and the simulated output filter.

audit (default): findings are recorded and the output is always created.
gate (opt-in):   a FAIL decision prevents writing that operation's output file.

This is a simulated output filter. The decision is made AFTER the operation has
computed its result, so it does not stop computation and does not enforce access.
It is not an access control, not a security boundary and not legal compliance.
Outputs written by other code, or copies made outside this process, are not stopped.
"""
from __future__ import annotations

MODES = ("audit", "gate")


def gate_outcome(decision: str, mode: str = "audit") -> dict:
    if mode not in MODES:
        raise ValueError(f"gate mode must be one of {MODES}")
    would_block = decision == "FAIL"
    blocked = mode == "gate" and would_block
    return {
        "mode": mode,
        "would_block": would_block,
        "blocked": blocked,
        "output_created": not blocked,
        "boundary": "simulated output filter applied after computation; not an access control",
    }

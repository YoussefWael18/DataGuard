"""Reading stored observations and matching them to operations. Never fuzzy-matches."""
from __future__ import annotations

import json
from pathlib import Path

from .recorder import observation_core_hash


def load_observations(run_dir) -> tuple[list[dict], list[str]]:
    """Read a run's JSONL. Bad lines are skipped with a warning; hash mismatches are flagged."""
    path = Path(run_dir) / "observations.jsonl"
    warnings: list[str] = []
    if not path.exists():
        return [], [f"no observations file in {Path(run_dir).name}"]
    out: list[dict] = []
    with open(path, encoding="utf-8") as fh:
        for number, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            try:
                obs = json.loads(line)
            except json.JSONDecodeError:
                warnings.append(f"line {number} is not valid JSON; skipped")
                continue
            ok = observation_core_hash(obs) == obs.get("observation_sha256")
            if not ok:
                warnings.append(f"observation {obs.get('observation_id')} failed its content hash check")
            obs["integrity_ok"] = ok
            out.append(obs)
    return out, warnings


def correlate(observations: list[dict], *, operation_id: str, output_asset: str | None = None,
              job_name: str | None = None, dataset_id: str | None = None) -> dict:
    """Match an operation to its observation, most explicit key first.

    Never fuzzy-matches: if a step finds more than one candidate, the result is
    'ambiguous' and no candidate is chosen. The dataset/time step is low confidence.
    """
    ends = [o for o in observations if o.get("event") in ("COMPLETE", "FAIL")]
    steps = [
        ("explicit_operation_id", "high", lambda o: o.get("operation_id") == operation_id),
        ("job_name", "high", lambda o: job_name is not None and o.get("job_name") == job_name),
        ("output_asset", "medium", lambda o: output_asset is not None and output_asset in o.get("outputs", [])),
        ("dataset_and_time_window", "low", lambda o: dataset_id is not None and dataset_id in o.get("inputs", [])),
    ]
    for method, confidence, pred in steps:
        cands = [o for o in ends if pred(o)]
        if not cands:
            continue
        ids = [o["observation_id"] for o in cands]
        if len(cands) > 1:
            return {"method": method, "confidence": confidence, "status": "ambiguous", "observation_ids": ids,
                    "observation": None, "reason": f"{len(cands)} candidates matched by {method}; no candidate chosen"}
        return {"method": method, "confidence": confidence, "status": "matched", "observation_ids": ids,
                "observation": cands[0], "reason": f"matched by {method} ({confidence} confidence)"}
    return {"method": None, "confidence": None, "status": "missing", "observation_ids": [], "observation": None,
            "reason": "no completed observation matched this operation"}


def observation_status(corr: dict) -> str:
    """Map a correlation result to the status used by the detector."""
    if corr["status"] == "missing":
        return "missing"
    if corr["status"] == "ambiguous":
        return "ambiguous"
    if corr.get("confidence") == "low":
        return "ambiguous"
    obs = corr["observation"]
    return "observed_failed" if obs.get("event") == "FAIL" else "observed_complete"

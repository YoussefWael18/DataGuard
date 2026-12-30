"""Bounded local runtime observation.

What this is: a recorder that writes START / COMPLETE / FAIL events for operation
boundaries that call it. Each event is an append-only JSON line under
outputs/runs/<run_id>/observations.jsonl.

What this is NOT:
  * Not a tracer. Code outside an instrumented boundary is invisible here.
  * Not OpenLineage or OpenTelemetry. Spans are a tracing concept; these events
    describe dataset inputs and outputs only. No remote transport is used.
  * Not a source of raw data. Only asset IDs, schema hashes, content hashes,
    row counts and flags are stored. Raw rows and SQL are never stored.

Failure to persist an observation never stops the user's operation: the failure is
appended to `recorder.warnings`, which the run report shows.
"""
from __future__ import annotations

import functools
import hashlib
import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .utils import sha256_obj
from .safety import safe_join, validate_id

EVENTS = ("START", "COMPLETE", "FAIL")
OBSERVATION_SCHEMA = "dataguard.observation/1"
TIMESTAMP_FIELDS = ("event_time", "observed_at", "observation_sha256")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    return "run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]


def describe_frame(df: pd.DataFrame) -> dict:
    """Hashes and shape of a DataFrame. Nothing about individual values is kept."""
    schema = [[str(c), str(df[c].dtype)] for c in df.columns]
    row_hashes = pd.util.hash_pandas_object(df, index=False).values.tobytes()
    return {
        "schema_hash": sha256_obj(schema),
        "content_hash": hashlib.sha256(row_hashes).hexdigest(),
        "row_count": int(len(df)),
        "column_count": int(df.shape[1]),
    }


def observation_core_hash(obs: dict) -> str:
    """Hash of an observation's content. Timestamps are excluded so reruns with the same content match."""
    core = {k: v for k, v in obs.items() if k not in TIMESTAMP_FIELDS and k != "integrity_ok"}
    return sha256_obj(core)


class _Handle:
    """Yielded by RuntimeLineageRecorder.operation(); lets the caller attach output hashes."""

    def __init__(self) -> None:
        self.output_hashes: dict = {}

    def record_output(self, asset_id: str, df: pd.DataFrame) -> None:
        self.output_hashes[asset_id] = describe_frame(df)


class RuntimeLineageRecorder:
    def __init__(self, root, *, run_id: str | None = None, enabled: bool = True,
                 job_namespace: str = "dataguard") -> None:
        self.enabled = enabled
        self.run_id = new_run_id() if run_id is None else run_id
        self.job_namespace = job_namespace
        validate_id(self.run_id, "run_id")  # before any directory is created
        self.run_dir = safe_join(Path(root) / "runs", self.run_id)
        self.path = self.run_dir / "observations.jsonl"
        self.warnings: list[str] = []
        self.observations: list[dict] = []
        self.persisted = False
        self._seq = 0
        if self.enabled:
            try:
                self.run_dir.mkdir(parents=True, exist_ok=False)
                self.persisted = True
            except FileExistsError as exc:
                raise FileExistsError(f"run {self.run_id} already exists; refusing to overwrite it") from exc
            except OSError as exc:
                self.warnings.append(f"run folder could not be created ({exc.strerror}); observations are kept in memory only")

    # ---- emitting -------------------------------------------------------
    def emit(self, event: str, operation_id: str, *, job_name: str | None = None, inputs=(), outputs=(),
             kind: str = "unknown", executor: str = "none", input_hashes: dict | None = None,
             output_hashes: dict | None = None, status: str | None = None, error_class: str | None = None,
             source_kind: str = "observed", evidence_strength: str = "runtime_instrumented") -> dict:
        if event not in EVENTS:
            raise ValueError(f"event must be one of {EVENTS}")
        self._seq += 1
        obs = {
            "schema": OBSERVATION_SCHEMA,
            "run_id": self.run_id,
            "seq": self._seq,
            "observation_id": f"{self.run_id}:{self._seq:06d}:{event}",
            "event": event,
            "operation_id": operation_id,
            "job_name": job_name or f"{self.job_namespace}.{operation_id}",
            "inputs": list(inputs),
            "outputs": list(outputs),
            "kind": kind,
            "executor": executor,
            "status": status,
            "error_class": error_class,
            "input_hashes": dict(input_hashes or {}),
            "output_hashes": dict(output_hashes or {}),
            "source_kind": source_kind,
            "evidence_strength": evidence_strength,
            "source": "instrumented_boundary",
            "privacy": {"raw_data_stored": False, "sql_stored": False},
            "event_time": _now(),
            "observed_at": _now(),
        }
        obs["observation_sha256"] = observation_core_hash(obs)
        self.observations.append(obs)
        if self.persisted:
            self._persist(obs)
        return obs

    def safe_emit(self, *args, **kwargs) -> dict | None:
        """emit() that never raises. Used around user operations."""
        try:
            return self.emit(*args, **kwargs)
        except Exception as exc:  # observation problems must not break the data operation
            self.warnings.append(f"observation not recorded: {type(exc).__name__}")
            return None

    def _persist(self, obs: dict) -> None:
        try:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(obs, sort_keys=True) + "\n")
        except OSError as exc:
            self.warnings.append(f"observation {obs['observation_id']} not persisted ({exc.strerror}); kept in memory")

    # ---- instrumentation helpers ------------------------------------------
    @contextmanager
    def operation(self, operation_id: str, *, inputs=(), outputs=(), kind: str = "unknown",
                  executor: str = "none", job_name: str | None = None, input_hashes: dict | None = None):
        """Context manager: START on entry, COMPLETE on success, FAIL (then re-raise) on error."""
        common = dict(job_name=job_name, inputs=inputs, outputs=outputs, kind=kind, executor=executor,
                      input_hashes=input_hashes)
        self.safe_emit("START", operation_id, **common)
        handle = _Handle()
        try:
            yield handle
        except BaseException as exc:
            self.safe_emit("FAIL", operation_id, status="failed", error_class=type(exc).__name__,
                           output_hashes=handle.output_hashes, **common)
            raise
        else:
            self.safe_emit("COMPLETE", operation_id, status="ok", output_hashes=handle.output_hashes, **common)

    def observe(self, operation_id: str, *, inputs=(), outputs=(), kind: str = "unknown", executor: str = "none"):
        """Decorator form of operation(). The wrapped function's return value is passed through."""
        def deco(fn):
            @functools.wraps(fn)
            def wrapper(*args, **kwargs):
                with self.operation(operation_id, inputs=inputs, outputs=outputs, kind=kind, executor=executor):
                    return fn(*args, **kwargs)
            return wrapper
        return deco


# ---- reading and correlating ------------------------------------------------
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

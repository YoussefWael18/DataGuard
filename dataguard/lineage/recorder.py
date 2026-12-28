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

from ..core.utils import sha256_obj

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
        self.run_id = run_id or new_run_id()
        self.job_namespace = job_namespace
        self.run_dir = Path(root) / "runs" / self.run_id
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

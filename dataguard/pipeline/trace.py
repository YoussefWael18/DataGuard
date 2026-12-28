"""Step-by-step trace of one pipeline run, for people (the GUI workflow view) rather than for evidence.

A trace records what each stage read, produced and decided, with wall-clock timings. It holds names,
counts, hashes and rule messages only: no row values. It is not an input to any decision, and it is not
part of the evidence hash. The runtime observations (dataguard.lineage.recorder) remain the evidence.
"""
from __future__ import annotations

import time
from contextlib import contextmanager

STAGES = [
    ("ingest", "Ingest", "Parse the file, hash it, read its schema. No row values leave memory."),
    ("register", "Register", "Validate the manifest and bind it to the dataset hash."),
    ("clean", "Clean", "Drop duplicates and fill gaps. The boundary is observed at runtime."),
    ("features", "Features", "Each operation reads only its declared columns through a tracked view."),
    ("execute", "Execute", "Compute the report, model or segmentation in memory."),
    ("lineage", "Lineage", "Build the DAG. Every edge is labelled observed or declared."),
    ("propagate", "Propagate", "Push purpose restrictions from the source to every derived asset."),
    ("decide", "Decide", "Deterministic rules compare the purpose with the inherited policy."),
    ("ai_review", "AI review", "Local models read the purpose wording and the operation's metadata."),
    ("gate", "Gate", "Record the outcome, or withhold the output of a FAIL."),
    ("evidence", "Evidence", "Hash the inputs and the result so that the decision can be replayed."),
]


class NullTrace:
    """Default: records nothing."""
    enabled = False

    @contextmanager
    def step(self, stage, title, **fields):
        yield {}


class PipelineTrace:
    enabled = True

    def __init__(self) -> None:
        self.events: list[dict] = []
        self._t0 = time.perf_counter()

    @contextmanager
    def step(self, stage: str, title: str, *, operation_id: str | None = None, inputs=(), outputs=()):
        """Record one step. The yielded dict is the step's detail; the caller fills it in."""
        event = {"seq": len(self.events) + 1, "stage": stage, "title": title, "operation_id": operation_id,
                 "inputs": list(inputs), "outputs": list(outputs), "status": "ok", "detail": {},
                 "start_ms": round((time.perf_counter() - self._t0) * 1000, 3)}
        self.events.append(event)
        start = time.perf_counter()
        try:
            yield event["detail"]
        except Exception as exc:
            event["status"] = "failed"
            event["detail"]["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            event["duration_ms"] = round((time.perf_counter() - start) * 1000, 3)
            if "status" in event["detail"]:
                event["status"] = event["detail"].pop("status")

    def as_dict(self) -> dict:
        return {"schema": "dataguard.trace/1",
                "stages": [{"id": i, "title": t, "about": a} for i, t, a in STAGES], "events": self.events}

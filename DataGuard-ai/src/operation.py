"""OperationSpec: a typed view over the existing operation dictionaries.

Backward compatible: the legacy dict keys are preserved, `outputs` is optional
(output_asset is still the primary output), and an unknown kind or executor
becomes a generic operation with a recorded warning instead of an exception.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

MODEL_DEFAULT_TARGET = "purchase_history"


def declared_target(operation: dict) -> str | None:
    """The column a model operation reads as its outcome. An explicit target wins. A model operation with no
    target reads MODEL_DEFAULT_TARGET (the pipeline does the same), so that column is treated as used and checked."""
    if operation.get("target"):
        return str(operation["target"])
    return MODEL_DEFAULT_TARGET if operation.get("kind") == "model" else None


KNOWN_KINDS = ("report", "model", "segmentation")
KNOWN_EXECUTORS = ("pipeline_builtin", "none")


class OperationSpecError(ValueError):
    pass


@dataclass
class OperationSpec:
    operation_id: str
    dataset_id: str | None
    kind: str
    operation_purpose: str
    fields_used: list
    output_asset: str
    outputs: list = field(default_factory=list)
    feature_asset: str | None = None
    downstream_chain: list | None = None
    record_lineage: bool = True
    executor: str = "pipeline_builtin"
    inputs: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def is_generic(self) -> bool:
        """True when no built-in executor exists for this operation (unknown kind)."""
        return self.kind not in KNOWN_KINDS

    def outputs_list(self) -> list[str]:
        return list(self.outputs) if self.outputs else [self.output_asset]

    @classmethod
    def from_dict(cls, d: dict) -> "OperationSpec":
        if not isinstance(d, dict):
            raise OperationSpecError("an operation must be a mapping")
        op_id = d.get("operation_id")
        if not isinstance(op_id, str) or not op_id.strip():
            raise OperationSpecError("operation_id is required")
        output = d.get("output_asset")
        outputs = list(d.get("outputs") or [])
        if not output and outputs:
            output = outputs[0]
        if not isinstance(output, str) or not output.strip():
            raise OperationSpecError(f"{op_id}: output_asset (or outputs) is required")
        warnings = []
        kind = d.get("kind", "report")
        if kind not in KNOWN_KINDS:
            warnings.append(f"unknown operation kind '{kind}'; treated as a generic operation")
            kind = "unknown"
        executor = d.get("executor", "pipeline_builtin" if kind != "unknown" else "none")
        if executor not in KNOWN_EXECUTORS:
            warnings.append(f"unknown executor '{executor}'; treated as generic")
            executor = "none"
        if kind == "unknown":
            executor = "none"
        return cls(
            operation_id=op_id,
            dataset_id=d.get("dataset_id"),
            kind=kind,
            operation_purpose=d.get("operation_purpose") or "",
            fields_used=list(d.get("fields_used") or []),
            output_asset=output,
            outputs=outputs,
            feature_asset=d.get("feature_asset"),
            downstream_chain=d.get("downstream_chain"),
            record_lineage=bool(d.get("record_lineage", True)),
            executor=executor,
            inputs=list(d.get("inputs") or []),
            warnings=warnings,
        )

    def to_legacy_dict(self) -> dict:
        """The dict shape the existing pipeline and detector expect."""
        legacy = {
            "operation_id": self.operation_id,
            "dataset_id": self.dataset_id,
            "kind": self.kind,
            "operation_purpose": self.operation_purpose,
            "fields_used": list(self.fields_used),
            "output_asset": self.output_asset,
            "record_lineage": self.record_lineage,
        }
        if self.feature_asset is not None:
            legacy["feature_asset"] = self.feature_asset
        if self.downstream_chain is not None:
            legacy["downstream_chain"] = list(self.downstream_chain)
        if self.outputs:
            legacy["outputs"] = list(self.outputs)
        if self.inputs:
            legacy["inputs"] = list(self.inputs)
        return legacy


# ---------------------------------------------------------------------------
# Access tracking
# ---------------------------------------------------------------------------
# Attributes that expose the whole table at once. Code that uses them can read any
# column without naming it, so the access record is marked incomplete.
_WHOLE_FRAME_ATTRS = frozenset({"values", "to_numpy", "iloc", "loc", "iterrows", "itertuples",
                                "select_dtypes", "apply", "groupby", "to_dict", "to_csv", "to_records",
                                "sample", "describe", "agg", "mean", "sum", "median", "std", "copy"})


class TrackedFrame:
    """Read-only view of a DataFrame that records the columns operation code asks for.

    Explicit column access (tf["x"], tf[["x", "y"]]) is recorded exactly. Whole-table
    access (for example .values or .select_dtypes) cannot be attributed to columns, so
    it sets `whole_frame_access`; the detector treats that as an incomplete record.
    This is an audit of this prototype's own operation code. It is not a sandbox: code
    that reaches the underlying DataFrame some other way is not observed.
    """

    def __init__(self, df) -> None:
        self._df = df
        self.columns_read: set = set()
        self.whole_frame_access = False

    def __getitem__(self, key):
        if isinstance(key, str):
            self.columns_read.add(key)
        elif isinstance(key, (list, tuple, pd.Index)):
            self.columns_read.update(str(k) for k in key)
        else:
            self.whole_frame_access = True
        return self._df[key]

    def __getattr__(self, name):
        if name in _WHOLE_FRAME_ATTRS:
            self.whole_frame_access = True
        return getattr(self._df, name)

    def __len__(self) -> int:
        return len(self._df)

    def access_record(self) -> dict:
        return {"columns": sorted(self.columns_read), "whole_frame": bool(self.whole_frame_access)}

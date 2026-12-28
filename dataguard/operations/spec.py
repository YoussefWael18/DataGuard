"""OperationSpec: a typed view over the existing operation dictionaries.

Backward compatible: the legacy dict keys are preserved, `outputs` is optional
(output_asset is still the primary output), and an unknown kind or executor
becomes a generic operation with a recorded warning instead of an exception.
"""
from __future__ import annotations

from dataclasses import dataclass, field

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

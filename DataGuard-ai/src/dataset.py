"""One dataset interface for the CLI, the dashboard, the pipeline and the evaluation.

    load_dataset(source, fmt=..., label=..., schema=..., sensitive_fields=...) -> (DataFrame, metadata)

Layers, in order:
  1. input_loader.load_table: format detection (CSV, JSON, Parquet), UTF-8 and size checks, empty
     input and duplicate-column rejection.
  2. apply_schema (optional): an explicit schema overrides inference. Declared columns are converted
     with a fixed rule set. Conversion failures are reported as counts per column, never as values.

Null policy (applies to every format): values the parser reads as missing (an empty CSV cell, a JSON
null, a Parquet null) stay missing. A declared column keeps missing values under a nullable dtype
(Int64, boolean, string, datetime64). Nothing else is treated as missing.

Column policy: a declared column that is absent is an error if it is required, and is added as all
missing if it is optional. A column that is present but not declared is kept and listed by name in
the metadata; set allow_extra=False to reject it instead.

Metadata never contains row values or the absolute path of the file.
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from .input_loader import DEFAULT_MAX_BYTES, InputFormatError, load_table
from .utils import sha256_obj

SCHEMA_TYPES = ("int", "float", "str", "bool", "datetime")
_TRUE = {"true", "t", "yes", "y", "1"}
_FALSE = {"false", "f", "no", "n", "0"}


def normalise_schema(schema: dict | None) -> dict | None:
    """Validate an explicit schema. Shape:
        {"columns": {"name": "int" | "float" | "str" | "bool" | "datetime", ...},
         "required": ["name", ...]          # optional; default: every declared column
         "allow_extra": True}                # optional; False rejects undeclared columns
    Raises InputFormatError with a safe message for any problem."""
    if schema is None:
        return None
    if not isinstance(schema, dict) or not isinstance(schema.get("columns"), dict) or not schema["columns"]:
        raise InputFormatError("A schema needs a non-empty 'columns' mapping of name to type.")
    bad = {c: t for c, t in schema["columns"].items() if t not in SCHEMA_TYPES}
    if bad:
        raise InputFormatError(f"Unknown schema types for columns {sorted(bad)}. Use one of {list(SCHEMA_TYPES)}.")
    required = schema.get("required", list(schema["columns"]))
    unknown_required = sorted(set(required) - set(schema["columns"]))
    if unknown_required:
        raise InputFormatError(f"'required' names columns that are not declared: {unknown_required}")
    return {"columns": dict(schema["columns"]), "required": list(required),
            "allow_extra": bool(schema.get("allow_extra", True))}


def _convert(series: pd.Series, kind: str) -> tuple[pd.Series, int]:
    """Convert one column. Returns (converted, number of non-missing values that could not be read)."""
    present = series.notna()
    if kind == "str":
        return series.astype("string"), 0
    if kind in ("int", "float"):
        numbers = pd.to_numeric(series, errors="coerce")
        failed = int((present & numbers.isna()).sum())
        if kind == "int":
            integral = numbers.dropna()
            not_whole = int((integral % 1 != 0).sum())
            failed += not_whole
            return numbers.astype("Int64") if failed == 0 else numbers, failed
        return numbers.astype("float64"), failed
    if kind == "bool":
        text = series.astype("string").str.strip().str.lower()
        mapped = text.map(lambda v: True if v in _TRUE else (False if v in _FALSE else None))
        failed = int((present & mapped.isna()).sum())
        return mapped.astype("boolean"), failed
    if kind == "datetime":
        parsed = pd.to_datetime(series, errors="coerce", format="ISO8601")
        failed = int((present & parsed.isna()).sum())
        return parsed, failed
    raise InputFormatError(f"Unknown schema type {kind!r}")


def apply_schema(df: pd.DataFrame, schema: dict) -> tuple[pd.DataFrame, dict]:
    """Apply a normalised schema. Raises InputFormatError on missing required columns, rejected extra
    columns or values that cannot be converted. Returns (table, report) with no row values in report."""
    declared = schema["columns"]
    present = set(map(str, df.columns))
    missing_required = [c for c in schema["required"] if c not in present]
    if missing_required:
        raise InputFormatError(f"Missing required columns: {sorted(missing_required)}")
    unexpected = sorted(present - set(declared))
    if unexpected and not schema["allow_extra"]:
        raise InputFormatError(f"Columns not in the schema (allow_extra is off): {unexpected}")
    out = df.copy()
    missing_optional = sorted(c for c in declared if c not in present)
    for c in missing_optional:
        out[c] = pd.Series([None] * len(out), index=out.index, dtype="object")
    failures: dict[str, int] = {}
    for c, kind in declared.items():
        converted, failed = _convert(out[c], kind)
        if failed:
            failures[c] = failed
        else:
            out[c] = converted
    if failures:
        detail = ", ".join(f"{c} ({n} value{'s' if n != 1 else ''} as {declared[c]})" for c, n in sorted(failures.items()))
        raise InputFormatError(f"Values cannot be read with the schema: {detail}. Values are not shown.")
    ordered = list(declared) + [c for c in out.columns if c not in declared]
    report = {"declared": dict(declared), "required": list(schema["required"]),
              "unexpected_columns": unexpected, "missing_optional_columns": missing_optional,
              "allow_extra": schema["allow_extra"], "schema_sha256": sha256_obj(sorted(declared.items()))}
    return out[ordered], report


def load_dataset(source, *, fmt: str | None = None, label: str | None = None, schema: dict | None = None,
                 sensitive_fields=(), max_bytes: int = DEFAULT_MAX_BYTES) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The single entry point for reading a dataset. Raises InputFormatError with a UI-safe message."""
    normalised = normalise_schema(schema)
    text_columns = [c for c, t in normalised["columns"].items() if t == "str"] if normalised else []
    df, meta = load_table(source, fmt=fmt, label=label, max_bytes=max_bytes, sensitive_fields=sensitive_fields,
                          text_columns=text_columns)
    if normalised is not None:
        df, report = apply_schema(df, normalised)
        meta["schema"] = report
        meta["privacy"]["contains_sensitive_fields"] = sorted(set(df.columns) & set(sensitive_fields))
        meta["columns"] = [str(c) for c in df.columns]
        meta["dtypes"] = {str(c): str(df[c].dtype) for c in df.columns}
        meta["schema_hash"] = sha256_obj([[str(c), str(df[c].dtype)] for c in df.columns])
    else:
        meta["schema"] = None
    return df, meta

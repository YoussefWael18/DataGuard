"""Local, offline table loading with deterministic input metadata.

Supported: CSV, Parquet (needs pyarrow, guarded), and tabular JSON (a list of flat
records, or {"records": [...]}). Pickle and any network access are not used.

The metadata never contains the absolute path of the file, only a label (the
basename by default) and hashes, so it can be shared without leaking folder names.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
from pathlib import Path

import pandas as pd

from .utils import sha256_obj

SUPPORTED_FORMATS = ("csv", "parquet", "json")
DEFAULT_MAX_BYTES = 50 * 1024 * 1024
_EXT = {"csv": "csv", "parquet": "parquet", "pq": "parquet", "json": "json"}


class InputFormatError(ValueError):
    """Unsupported, malformed, empty or oversized input. The message is safe to show in the UI."""


def _detect_format(name: str | None, fmt: str | None) -> str:
    if fmt:
        f = str(fmt).lower().lstrip(".")
    else:
        suffix = Path(name or "").suffix.lower().lstrip(".")
        f = _EXT.get(suffix, suffix)
    if f not in SUPPORTED_FORMATS:
        raise InputFormatError(
            f"Unsupported format '{f or 'unknown'}'. Supported: csv, parquet, json (flat tabular records).")
    return f


def read_bounded_file(path, max_bytes: int = DEFAULT_MAX_BYTES) -> bytes:
    """Read a file for the loader. Refuses a file over max_bytes before reading it, refuses one that grows
    while it is read, and reports unreadable files as InputFormatError. Use this instead of Path.read_bytes()."""
    return _read_bytes(Path(path), None, max_bytes)[1]


def _read_bytes(source, label, max_bytes: int = DEFAULT_MAX_BYTES) -> tuple[str, bytes]:
    """Read at most max_bytes + 1 bytes. Oversized inputs are refused before the whole file is read."""
    limit_msg = "The file is larger than the limit of {:,} bytes."
    if isinstance(source, (str, Path)):
        p = Path(source)
        try:
            size = p.stat().st_size
        except FileNotFoundError as exc:
            raise InputFormatError(f"File not found: {p.name}") from exc
        except OSError as exc:
            raise InputFormatError(f"Could not read {p.name}: {exc.strerror}") from exc
        if size > max_bytes:
            raise InputFormatError(limit_msg.format(max_bytes))
        try:
            with open(p, "rb") as fh:
                # Request only what the file can hold: CPython allocates the requested size up front, so
                # asking for max_bytes + 1 would reserve the whole limit even for a tiny file.
                data = fh.read(min(size, max_bytes) + 1)
        except OSError as exc:
            raise InputFormatError(f"Could not read {p.name}: {exc.strerror}") from exc
        if len(data) > size:
            raise InputFormatError("The file changed while it was being read; try again.")
        return p.name, data
    if isinstance(source, (bytes, bytearray)):
        if len(source) > max_bytes:
            raise InputFormatError(limit_msg.format(max_bytes))
        return label or "upload", bytes(source)
    if hasattr(source, "read"):
        size = getattr(source, "size", None)  # e.g. Streamlit UploadedFile
        if isinstance(size, int) and size > max_bytes:
            raise InputFormatError(limit_msg.format(max_bytes))
        data = source.read(max_bytes + 1)
        if isinstance(data, str):
            data = data.encode("utf-8")
        return getattr(source, "name", None) or label or "upload", bytes(data)
    raise InputFormatError("Unsupported input type; pass a path, bytes or a file-like object.")


def _parse_csv(data: bytes, text_columns=()) -> pd.DataFrame:
    # pandas silently renames duplicate headers (a, a -> a, a.1); check the raw header first.
    try:
        header = next(csv.reader(io.StringIO(data.decode("utf-8-sig").splitlines()[0] if data.strip() else "")), [])
    except UnicodeDecodeError as exc:
        raise InputFormatError("CSV must be UTF-8 encoded.") from exc
    except (StopIteration, IndexError):
        header = []
    dupes = sorted({h for h in header if header.count(h) > 1})
    if dupes:
        raise InputFormatError(f"Duplicate column names: {dupes}")
    try:
        # text_columns are read as strings so codes such as 00123 keep their leading zeros
        dtype = {c: str for c in text_columns} if text_columns else None
        return pd.read_csv(io.BytesIO(data), encoding="utf-8", dtype=dtype)
    except UnicodeDecodeError as exc:
        raise InputFormatError("CSV must be UTF-8 encoded.") from exc
    except pd.errors.EmptyDataError as exc:
        raise InputFormatError("The CSV file has no header row.") from exc
    except pd.errors.ParserError as exc:
        raise InputFormatError(f"Malformed CSV: {exc}") from exc


def _parse_parquet(data: bytes) -> pd.DataFrame:
    if importlib.util.find_spec("pyarrow") is None:
        raise InputFormatError("Parquet support needs the pyarrow package, which is not installed.")
    try:
        return pd.read_parquet(io.BytesIO(data))
    except Exception as exc:  # pyarrow raises several types for corrupt files
        raise InputFormatError(f"Malformed Parquet file: {type(exc).__name__}") from exc


def _parse_json(data: bytes) -> pd.DataFrame:
    try:
        obj = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InputFormatError(f"Malformed JSON: {exc}") from exc
    if isinstance(obj, dict) and "records" in obj:
        obj = obj["records"]
    if not isinstance(obj, list) or not all(isinstance(r, dict) for r in obj):
        raise InputFormatError("Tabular JSON must be a list of records, or {\"records\": [...]}.")
    for rec in obj:
        for key, value in rec.items():
            if isinstance(value, (dict, list)):
                raise InputFormatError(f"Nested value in field '{key}': only flat tabular JSON is supported.")
    return pd.DataFrame(obj)


def describe_table(df: pd.DataFrame, sensitive_fields=()) -> dict:
    """Schema and privacy metadata for a loaded table. No row values are included."""
    columns = [str(c) for c in df.columns]
    schema = [[str(c), str(df[c].dtype)] for c in df.columns]
    flagged = sorted(set(columns) & set(sensitive_fields))
    return {
        "columns": columns,
        "dtypes": {c: d for c, d in schema},
        "schema_hash": sha256_obj(schema),
        "row_count": int(len(df)),
        "column_count": int(df.shape[1]),
        "privacy": {
            "raw_rows_stored": False,
            "contains_sensitive_fields": flagged,
            "redaction": "hash_and_schema_only",
            "note": "Sensitive fields are flagged, not removed. Raw rows never enter reports or observations.",
        },
    }


def load_table(source, *, fmt: str | None = None, label: str | None = None,
               max_bytes: int = DEFAULT_MAX_BYTES, sensitive_fields=(), text_columns=()) -> tuple[pd.DataFrame, dict]:
    """Load a local table and return (DataFrame, metadata). Raises InputFormatError on bad input."""
    name, data = _read_bytes(source, label, max_bytes)
    if not data:
        raise InputFormatError("The file is empty.")
    if len(data) > max_bytes:
        raise InputFormatError(f"The file is larger than the limit of {max_bytes:,} bytes.")
    fmt_name = _detect_format(name, fmt)
    parsers = {"csv": lambda d: _parse_csv(d, text_columns), "parquet": _parse_parquet, "json": _parse_json}
    df = parsers[fmt_name](data)
    if df.shape[0] == 0 or df.shape[1] == 0:
        raise InputFormatError("The table has no rows or no columns.")
    if df.columns.duplicated().any():
        dupes = sorted({str(c) for c in df.columns[df.columns.duplicated()]})
        raise InputFormatError(f"Duplicate column names: {dupes}")
    meta = describe_table(df, sensitive_fields)
    meta.update({
        "format": fmt_name,
        "label": label or Path(name).name,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    })
    return df, meta

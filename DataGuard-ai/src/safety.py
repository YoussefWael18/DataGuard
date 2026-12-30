"""Path and identifier safety.

Every identifier that can become part of a file or directory name (run IDs, operation IDs, asset IDs,
dataset IDs, bundle names) must match IDENT_RE. Paths are built only through safe_join(), which:
  1. validates each path component against IDENT_RE (no dots, separators, NUL, spaces, or leading symbols);
  2. refuses any existing component that is a symlink;
  3. resolves the result and checks it is still inside the base directory.

The character rule is the first line of defence; the resolved-path check is the second. Neither is
relied on alone. Validation happens before any directory or file is created.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

IDENT_MAX = 64
IDENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,%d}$" % (IDENT_MAX - 1))
ALLOWED_SUFFIXES = (".json", ".md", ".csv", ".jsonl", ".png")


class UnsafePathError(ValueError):
    """An identifier or path would leave its designated directory, or is malformed."""


def validate_id(value, kind: str = "identifier") -> str:
    if not isinstance(value, str):
        raise UnsafePathError(f"{kind} must be a string")
    if "\x00" in value:
        raise UnsafePathError(f"{kind} contains a NUL byte")
    if not IDENT_RE.match(value):
        raise UnsafePathError(
            f"{kind} {value!r} is not allowed: use 1-{IDENT_MAX} letters, digits, '_' or '-', "
            "starting with a letter or digit")
    return value


def safe_join(base, *parts: str, suffix: str = "") -> Path:
    """Return base/part1/.../partN(suffix), or raise UnsafePathError. Nothing is created."""
    if not parts:
        raise UnsafePathError("no path components given")
    if suffix and suffix not in ALLOWED_SUFFIXES:
        raise UnsafePathError(f"file suffix {suffix!r} is not allowed")
    names = [validate_id(p, "path component") for p in parts]
    base = Path(base)
    names[-1] = names[-1] + suffix
    cur = base
    for n in names:
        cur = cur / n
        if cur.is_symlink():
            raise UnsafePathError(f"refusing to follow a symbolic link: {cur.name}")
    target = base.joinpath(*names)
    if not target.resolve(strict=False).is_relative_to(base.resolve(strict=False)):
        raise UnsafePathError("resolved path escapes its base directory")
    return target


def safe_write_json(base, name: str, obj, *, suffix: str = ".json") -> Path:
    path = safe_join(base, name, suffix=suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise UnsafePathError("refusing to overwrite a symbolic link")
    path.write_text(json.dumps(obj, indent=2, sort_keys=True, default=str), encoding="utf-8")
    return path


def safe_write_text(base, name: str, text: str, *, suffix: str) -> Path:
    path = safe_join(base, name, suffix=suffix)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        raise UnsafePathError("refusing to overwrite a symbolic link")
    path.write_text(text, encoding="utf-8")
    return path


def validate_operations(operations, dataset_id: str | None = None) -> list[str]:
    """Return a list of identifier problems (empty when all are safe). Raises nothing; callers decide."""
    problems: list[str] = []

    def check(value, label):
        try:
            validate_id(value, label)
        except UnsafePathError as exc:
            problems.append(str(exc))

    if dataset_id is not None:
        check(dataset_id, "dataset_id")
    for i, op in enumerate(operations or []):
        if not isinstance(op, dict):
            problems.append(f"operation #{i + 1} must be a mapping")
            continue
        oid = op.get("operation_id")
        check(oid, f"operation_id (operation #{i + 1})")
        check(op.get("output_asset"), f"output_asset of {oid!r}")
        if op.get("feature_asset") is not None:
            check(op.get("feature_asset"), f"feature_asset of {oid!r}")
        for key in ("outputs", "downstream_chain"):
            for asset in op.get(key) or []:
                check(asset, f"{key} entry of {oid!r}")
        for key in ("fields_used",):
            for f in op.get(key) or []:
                if not isinstance(f, str) or "\x00" in f or f.strip() == "":
                    problems.append(f"field name in {oid!r} must be a non-empty string")
        if op.get("target") is not None and (not isinstance(op["target"], str) or "\x00" in op["target"]):
            problems.append(f"target of {oid!r} must be a column name string")
    return problems

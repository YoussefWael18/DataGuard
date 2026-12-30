"""Manifest loading, validation and file hashing."""
from __future__ import annotations

from pathlib import Path

import yaml

from .utils import sha256_file  # noqa: F401  (re-exported as file_sha256)

REQUIRED_FIELDS = {
    "dataset_id": str,
    "version": str,
    "source": str,
    "owner": str,
    "approved_purpose": str,
    "allowed_uses": list,
    "forbidden_uses": list,
    "sensitive_fields": list,
}


class ManifestError(ValueError):
    pass


def load_yaml(path) -> dict:
    with open(path, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return data if data is not None else {}


def file_sha256(path) -> str:
    return sha256_file(path)


def _norm(text: str) -> str:
    return " ".join(str(text).lower().replace("-", " ").replace("_", " ").split())


def validate_manifest(manifest: dict, columns=None) -> list[str]:
    """Return a list of problems (empty list means the manifest is valid)."""
    errors: list[str] = []
    for key, typ in REQUIRED_FIELDS.items():
        if key not in manifest:
            errors.append(f"missing required field: {key}")
        elif not isinstance(manifest[key], typ):
            errors.append(f"field '{key}' must be of type {typ.__name__}")
        elif typ is str and not manifest[key].strip():
            errors.append(f"field '{key}' must not be empty")
    if errors:
        return errors
    if not manifest["allowed_uses"]:
        errors.append("allowed_uses must not be empty")
    if not manifest["forbidden_uses"]:
        errors.append("forbidden_uses must not be empty")
    overlap = {_norm(u) for u in manifest["allowed_uses"]} & {_norm(u) for u in manifest["forbidden_uses"]}
    if overlap:
        errors.append(f"uses are both allowed and forbidden: {sorted(overlap)}")
    if columns is not None:
        missing = [f for f in manifest["sensitive_fields"] if f not in set(columns)]
        if missing:
            errors.append(f"sensitive_fields not present in dataset: {missing}")
    return errors


def load_manifest(path, columns=None, validate: bool = True) -> dict:
    manifest = load_yaml(Path(path))
    if validate:
        errors = validate_manifest(manifest, columns)
        if errors:
            raise ManifestError("; ".join(errors))
    return manifest


BUNDLE_FILES = ("manifest.yaml", "policy.yaml", "operations.yaml")


def load_bundle(directory) -> dict:
    """Load one dataset bundle: manifest.yaml, policy.yaml and operations.yaml in one folder.

    Returns {"name", "path", "manifest", "policy", "operations"}. The manifest is not validated
    here (the pipeline and the preflight check validate it against the data's columns).
    """
    from .policy import load_policy  # local import: policy depends on this module
    from .safety import UnsafePathError, validate_id, validate_operations
    d = Path(directory)
    try:
        validate_id(d.name, "bundle name")
    except UnsafePathError as exc:
        raise ManifestError(str(exc)) from exc
    missing = [f for f in BUNDLE_FILES if not (d / f).exists()]
    if missing:
        raise ManifestError(f"bundle {d.name} is missing: {', '.join(missing)}")
    ops = load_yaml(d / "operations.yaml").get("operations") or []
    man = load_manifest(d / "manifest.yaml", validate=False)
    problems = validate_operations(ops, man.get("dataset_id"))
    if problems:
        raise ManifestError(f"bundle {d.name}: " + "; ".join(problems))
    return {"name": d.name, "path": str(d), "manifest": man,
            "policy": load_policy(d / "policy.yaml"), "operations": ops}

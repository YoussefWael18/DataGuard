"""Which model files the AI layer uses, where they come from, and how they are checked.

Models are downloaded once, on request (`python app.py models pull`), at a pinned revision, and verified by
SHA-256 every time they are loaded. Reviewing an operation never touches the network.
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from ..core.utils import sha256_file
from .errors import AdvisorUnavailable


@dataclass(frozen=True)
class ModelSpec:
    name: str
    repo: str
    revision: str
    licence: str
    role: str
    files: tuple          # ((path in repo, local name, sha256), ...)


MODELS = {
    "sentence": ModelSpec(
        "all-MiniLM-L6-v2", "sentence-transformers/all-MiniLM-L6-v2", "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        "Apache-2.0", "sentence embeddings: what is this phrase about?",
        (("onnx/model.onnx", "model.onnx", "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452"),
         ("tokenizer.json", "tokenizer.json", "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"))),
    "nli": ModelSpec(
        "nli-MiniLM2-L6-H768", "cross-encoder/nli-MiniLM2-L6-H768", "b95119ce93d3e065de6214e38cd4a97b0f2f2c6d",
        "Apache-2.0", "entailment: does this phrase imply that use?",
        (("onnx/model.onnx", "model.onnx", "807d33fffefd95ad60e2a91f54eed50a92aa53c077945a6842bb587a49a3fdf3"),
         ("tokenizer.json", "tokenizer.json", "82139106e603ee4e1d5bc99d056ccbed5a92bc24848b1b5a7137c26e00d0dbf6"))),
}


def models_dir() -> Path:
    default = Path(__file__).resolve().parents[2] / "models"
    return Path(os.environ.get("DATAGUARD_MODELS_DIR") or default)


def status(base: Path | None = None) -> list[dict]:
    """Per model: present and hash-verified?"""
    base = base or models_dir()
    out = []
    for key, m in MODELS.items():
        files = [(base / m.name / local, sha) for _, local, sha in m.files]
        present = all(p.exists() for p, _ in files)
        out.append({"key": key, "name": m.name, "repo": m.repo, "revision": m.revision[:12], "licence": m.licence,
                    "role": m.role, "present": present,
                    "verified": present and all(sha256_file(p) == sha for p, sha in files)})
    return out


def verified_folder(key: str, base: Path | None = None) -> Path:
    """Folder of one model, after checking every file hash. Raises AdvisorUnavailable otherwise."""
    m = MODELS[key]
    folder = (base or models_dir()) / m.name
    for _, local, sha in m.files:
        p = folder / local
        if not p.exists():
            raise AdvisorUnavailable(f"{m.name} is not installed (run: python app.py models pull)")
        if sha256_file(p) != sha:
            raise AdvisorUnavailable(f"{m.name}/{local} does not match its pinned SHA-256; refusing to load it")
    return folder


def pull(base: Path | None = None) -> list[dict]:
    """Download the pinned files that are missing. The only function in this package that uses the network."""
    from huggingface_hub import hf_hub_download
    base = base or models_dir()
    for m in MODELS.values():
        folder = base / m.name
        folder.mkdir(parents=True, exist_ok=True)
        for remote, local, sha in m.files:
            dest = folder / local
            if dest.exists() and sha256_file(dest) == sha:
                continue
            shutil.copy(hf_hub_download(m.repo, remote, revision=m.revision), dest)
    return status(base)

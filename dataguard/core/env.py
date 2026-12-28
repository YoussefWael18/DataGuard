"""Minimal .env support: KEY=VALUE lines, # comments. Real environment variables win over the file."""
from __future__ import annotations

import os
from pathlib import Path


def load_env(path) -> dict:
    path = Path(path)
    loaded = {}
    if not path.exists():
        return loaded
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip("\"'")
        if key and key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded

"""Finding the dataset bundles under config/bundles/ and the sample input each one ships with."""
from __future__ import annotations

from pathlib import Path

_SUPPORT = Path("data/raw/customer_support_data.csv")
_INPUTS = {"penguins": Path("data/penguins/penguins.csv")}


def list_bundles(root) -> list[str]:
    base = Path(root) / "config" / "bundles"
    return sorted(p.name for p in base.iterdir() if (p / "manifest.yaml").exists())


def default_input(root, name: str) -> Path:
    return Path(root) / _INPUTS.get(name, _SUPPORT)

"""Original embedding backend: WordLlama (static embeddings, loaded from local files only)."""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from .advisor import Advisor
from .errors import AdvisorUnavailable

MODEL_NAME = "l2_supercat"


class WordLlamaEmbedder:
    """Loads the pip-installed WordLlama model from local files only (downloads disabled)."""

    def __init__(self, cache_dir: Path | None = None):
        try:
            from wordllama import WordLlama
        except ImportError as exc:
            raise AdvisorUnavailable("the 'wordllama' package is not installed (pip install -r requirements-ai.txt)") from exc
        cache = Path(cache_dir) if cache_dir else Path.home() / ".cache" / "dataguard_wordllama"
        _ensure_offline_layout(cache)
        try:
            self.model = WordLlama.load(MODEL_NAME, cache_dir=cache, disable_download=True)
        except Exception as exc:
            raise AdvisorUnavailable(f"model files could not be loaded locally: {type(exc).__name__}") from exc

    def embed(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.embed(list(texts), norm=True), dtype=float)


def _ensure_offline_layout(cache: Path) -> None:
    """Workaround for wordllama 0.4.0.post1: its packaged tokenizer is looked up under 'tokenizer/' in the
    package but stored under 'tokenizers/'. Copy the packaged tokenizer config into the cache layout it
    expects. This copies a file that ships with the installed package; nothing is downloaded."""
    import wordllama
    pkg = Path(wordllama.__file__).parent
    name = "l2_supercat_tokenizer_config.json"
    dest = cache / "tokenizers" / name
    if not dest.exists():
        src = pkg / "tokenizers" / name
        if not src.exists():
            raise AdvisorUnavailable("the packaged tokenizer file is missing")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src, dest)


def default_advisor(cache_dir: Path | None = None) -> Advisor:
    """Advisor backed by the real WordLlama model. Raises AdvisorUnavailable if it cannot be loaded."""
    return Advisor(WordLlamaEmbedder(cache_dir), model_name="WordLlama l2_supercat (pretrained, local)")

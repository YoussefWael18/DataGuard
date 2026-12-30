"""Advisory semantic mapping with a local pretrained embedding model.

What it does
  * suggest_purpose(): maps a free-text operation purpose to the closest policy use
    (allowed or forbidden, including the policy's aliases), with similarity and a margin.
  * suggest_fields(): flags dataset column names that look semantically close to restricted
    policy fields (for example "mail" vs "email"). Column names only; no row values.

What it never does
  * It never issues PASS, never changes a deterministic decision, never overrides FAIL.
  * When the best match is weak or ambiguous it abstains and asks for human review.
  * It sends nothing over the network: the model is loaded from files on disk with downloads disabled.

Model: WordLlama l2_supercat (pip package `wordllama`, version pinned in requirements-ai.txt).
This is a pretrained static embedding model shipped inside the MIT-licensed wheel. It was not trained
or fine-tuned in this project. Its weights are described by the authors as derived from token embeddings
of Llama-family models, so the Llama licence terms may apply to the weights; this is not resolved here.
See docs/AI_FEATURE.md.

The embedder is injected. Tests use a deterministic stub (not a model); the real model is exercised by
tests that are skipped when the package is not installed.
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Purpose-mapping thresholds: chosen by calibration on the author-written DEV phrase set only
# (advisor_calibration.run_protocol; see results/advisor_calibration/advisor_calibration.json).
# They are not validated on independent data.
PURPOSE_THRESHOLD = 0.35   # minimum cosine similarity for a suggestion
PURPOSE_MARGIN = 0.20      # best must beat the runner-up by at least this much, or the case is ambiguous
# Field-name threshold: set by hand, NOT calibrated and NOT validated in this release.
FIELD_THRESHOLD = 0.60
MODEL_NAME = "l2_supercat"


class AdvisorUnavailable(RuntimeError):
    """The embedding model cannot be loaded here. The deterministic engine continues without advice."""


def _humanize(text: str) -> str:
    return re.sub(r"[_\-]+", " ", str(text)).strip().lower()


def _check_text_only(items, label: str) -> list[str]:
    """Advisor inputs must be plain strings (purposes, names). Anything else is refused: no row values."""
    if not isinstance(items, (list, tuple)) or not all(isinstance(x, str) for x in items):
        raise TypeError(f"{label} must be a list of strings")
    return [str(x) for x in items]


@dataclass
class Advice:
    status: str            # "suggested" | "abstain" | "unavailable"
    suggestion: str | None
    kind: str | None       # "allowed" | "forbidden" | None
    similarity: float | None
    runner_up: float | None
    reason: str

    def as_dict(self) -> dict:
        return {"status": self.status, "suggestion": self.suggestion, "kind": self.kind,
                "similarity": None if self.similarity is None else round(float(self.similarity), 4),
                "runner_up": None if self.runner_up is None else round(float(self.runner_up), 4),
                "reason": self.reason, "advisory_only": True}


class Advisor:
    def __init__(self, embedder, *, purpose_threshold: float = PURPOSE_THRESHOLD,
                 purpose_margin: float = PURPOSE_MARGIN, field_threshold: float = FIELD_THRESHOLD,
                 model_name: str = "unnamed"):
        self.embedder = embedder
        self.purpose_threshold = purpose_threshold
        self.purpose_margin = purpose_margin
        self.field_threshold = field_threshold
        self.model_name = model_name

    # ---- embedding helpers -------------------------------------------------
    def _embed(self, texts: list[str]) -> np.ndarray:
        vecs = np.asarray(self.embedder.embed(texts), dtype=float)
        if vecs.ndim != 2 or vecs.shape[0] != len(texts) or not np.all(np.isfinite(vecs)):
            raise ValueError("embedding output has the wrong shape or contains non-finite values")
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return vecs / np.where(norms == 0, 1.0, norms)

    # ---- purpose -> policy use ---------------------------------------------
    def suggest_purpose(self, purpose: str, policy_uses: dict) -> Advice:
        """policy_uses: {"allowed": {use: [aliases]}, "forbidden": {use: [aliases]}}."""
        purpose = _check_text_only([purpose], "purpose")[0].strip()
        if not purpose:
            return Advice("abstain", None, None, None, None, "no purpose declared: nothing to map")
        candidates: list[tuple[str, str, str]] = []  # (kind, use, text)
        for kind in ("allowed", "forbidden"):
            for use, aliases in policy_uses.get(kind, {}).items():
                for text in [use, *aliases]:
                    candidates.append((kind, use, _humanize(text)))
        if not candidates:
            return Advice("abstain", None, None, None, None, "no policy uses to compare against")
        try:
            q = self._embed([purpose.lower()])[0]
            C = self._embed([c[2] for c in candidates])
        except Exception as exc:
            return Advice("unavailable", None, None, None, None, f"model not available ({type(exc).__name__})")
        sims = C @ q
        best_by_use: dict[tuple[str, str], float] = {}
        for (kind, use, _), s in zip(candidates, sims):
            key = (kind, use)
            best_by_use[key] = max(best_by_use.get(key, -1.0), float(s))
        ranked = sorted(best_by_use.items(), key=lambda kv: kv[1], reverse=True)
        (kind, use), top = ranked[0]
        runner = ranked[1][1] if len(ranked) > 1 else None
        if top < self.purpose_threshold:
            return Advice("abstain", None, None, top, runner,
                          f"best similarity {top:.2f} is below {self.purpose_threshold:.2f}: please review")
        if runner is not None and top - runner < self.purpose_margin:
            return Advice("abstain", None, None, top, runner,
                          f"'{use}' and '{ranked[1][0][1]}' are too close ({top:.2f} vs {runner:.2f}): please review")
        return Advice("suggested", use, kind, top, runner,
                      f"closest policy use is {kind} '{use}' ({top:.2f}); advisory only")

    # ---- columns -> restricted fields --------------------------------------
    def suggest_fields(self, columns: list[str], restricted: list[str]) -> list[dict]:
        columns = _check_text_only(list(columns), "columns")
        restricted = _check_text_only(list(restricted), "restricted")
        if not columns or not restricted:
            return []
        try:
            R = self._embed([_humanize(r) for r in restricted])
            C = self._embed([_humanize(c) for c in columns])
        except Exception as exc:
            return [{"status": "unavailable", "reason": f"model not available ({type(exc).__name__})"}]
        out = []
        for col, vec in zip(columns, C):
            sims = R @ vec
            j = int(np.argmax(sims))
            s = float(sims[j])
            if col in restricted:
                continue  # already declared restricted: nothing to suggest
            if s >= self.field_threshold:
                out.append({"status": "suggested", "column": col, "similar_to": restricted[j],
                            "similarity": round(s, 4), "reason": "column name is close to a restricted field; review"})
        return out


# ---- the real model ----------------------------------------------------------------------------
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


def _risk_explanation(purpose: Advice, fields: list[dict]) -> str:
    """Template text built only from the advisory facts above. It explains the advice; it never decides."""
    parts = []
    if purpose.status == "suggested":
        parts.append(f"The purpose text is closest to the {purpose.kind} use '{purpose.suggestion}' "
                     f"(similarity {purpose.similarity:.2f}). The deterministic policy still makes the decision.")
        if purpose.kind == "forbidden":
            parts.append("Because the closest use is forbidden, a person should confirm the purpose before the output is used.")
    elif purpose.status == "abstain":
        parts.append(f"No policy use matched closely enough ({purpose.reason}). Human review is recommended.")
    else:
        parts.append(f"The advisor was unavailable ({purpose.reason}); the deterministic results stand alone.")
    suggested = [f for f in fields if f.get("status") == "suggested"]
    if suggested:
        cols = ", ".join(f["column"] for f in suggested)
        parts.append(f"Column name(s) resemble restricted fields: {cols}. Confirm whether they hold restricted data.")
    return " ".join(parts)


def advise_operation(advisor: Advisor, operation: dict, manifest: dict, policy: dict, columns: list[str]) -> dict:
    """Advisory block for one operation. Never used to decide anything.

    review_recommended is True whenever the purpose was not confidently mapped, the advisor was unavailable,
    or a column name resembles a restricted field. risk_explanation is template text (template_version
    below), not generated language."""
    aliases = policy.get("aliases") or {}
    allowed = {u: list((aliases.get("allowed") or {}).get(u, [])) for u in manifest.get("allowed_uses", [])}
    forbidden = {u: list((aliases.get("forbidden") or {}).get(u, [])) for u in manifest.get("forbidden_uses", [])}
    purpose = advisor.suggest_purpose(operation.get("operation_purpose") or "", {"allowed": allowed, "forbidden": forbidden})
    restricted = list(policy.get("restricted_fields") or [])
    fields = advisor.suggest_fields(list(columns), restricted)
    field_flags = [f for f in fields if f.get("status") == "suggested"]
    review = purpose.status != "suggested" or bool(field_flags) or any(f.get("status") == "unavailable" for f in fields)
    return {"purpose_mapping": purpose.as_dict(), "field_matches": fields, "model": advisor.model_name,
            "review_recommended": bool(review), "risk_explanation": _risk_explanation(purpose, fields),
            "risk_explanation_template": "template_v1",
            "advisory_only": True, "note": "Suggestions never change the deterministic decision."}


def model_provenance() -> dict:
    """What produced the advisory suggestions: package and version, the local files' SHA-256 hashes and
    the dependency versions. Hashes are of the files as installed; nothing is downloaded to compute them."""
    import hashlib
    import importlib.metadata as md
    import wordllama
    pkg = Path(wordllama.__file__).parent
    files = {"weights": pkg / "weights" / "l2_supercat_256.safetensors",
             "tokenizer": pkg / "tokenizers" / "l2_supercat_tokenizer_config.json"}
    recorded = {}
    for key, path in files.items():
        if path.exists():
            recorded[key] = {"file": path.name, "bytes": path.stat().st_size,
                             "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        else:
            recorded[key] = None
    def _version(name):
        try:
            return md.version(name)
        except md.PackageNotFoundError:
            return None
    return {"model": MODEL_NAME, "package": "wordllama", "package_version": _version("wordllama"),
            "source": "pip wheel; loaded from local files with downloads disabled",
            "files": recorded,
            "dependencies": {"numpy": np.__version__, "tokenizers": _version("tokenizers")},
            "thresholds": {"purpose_threshold": PURPOSE_THRESHOLD, "purpose_margin": PURPOSE_MARGIN,
                           "field_threshold": FIELD_THRESHOLD}}

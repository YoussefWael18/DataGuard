"""DataGuard AI: the AI compatibility model.

What the model scores
  * compatibility_raw = best cosine similarity of the operation purpose to an ALLOWED policy use (or alias)
                        minus the best similarity to a FORBIDDEN policy use (or alias).
                        Range about -1..1. Positive means the wording is closer to an allowed use.
  * compatibility_p   = sigmoid(a * compatibility_raw + b). The two parameters (a, b) are fitted by logistic
                        regression on the CALIBRATION split only (src/ai_calibration.py). This is Platt
                        scaling. It is calibrated for that split's distribution. It is NOT a universal
                        probability, and it has not been validated on independent data.
  * risk_similarity   = best cosine similarity between a checked field name (fields_used and target) and a
                        restricted field name. Raw, uncalibrated, column names only. Informational.
  * label             = COMPATIBLE if p >= t_high, INCOMPATIBLE if p <= t_low, otherwise UNCERTAIN.
                        t_low and t_high come from config/ai_thresholds.json.

Inputs used: the operation purpose text, the approved use lists and their aliases from the policy and
manifest, and the checked field names. Row values are never read. The dataset description (approved
purpose) is included as an allowed-side candidate and reported in the explanation; it is not a separate
feature.

Embedder: the same injected embedder interface as src/advisor.py (`.embed(list[str]) -> 2-D array`).
Tests use a deterministic stub. The shipped model is WordLlama (pretrained, local files only).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .advisor import _humanize

MODEL_VERSION = "ai-compat-1.0"
METHOD = "WordLlama cosine margin (allowed minus forbidden), Platt-scaled on the calibration split"
LABELS = ("COMPATIBLE", "INCOMPATIBLE", "UNCERTAIN")
ROOT = Path(__file__).resolve().parent.parent
THRESHOLDS_PATH = ROOT / "config" / "ai_thresholds.json"
RISK_NOTE = "raw cosine between column names and restricted field names; uncalibrated; informational only"


class ThresholdConfigError(ValueError):
    """The thresholds file is missing, malformed or out of range. The hybrid mode is then not offered."""


@dataclass
class AIParams:
    platt_a: float
    platt_b: float
    t_low: float
    t_high: float
    calibration_sha256: str | None = None
    model_name: str = "unnamed"

    def validate(self) -> "AIParams":
        for name, value in (("platt_a", self.platt_a), ("platt_b", self.platt_b),
                            ("t_low", self.t_low), ("t_high", self.t_high)):
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(float(value)):
                raise ThresholdConfigError(f"{name} must be a finite number")
        if not (0.0 < self.t_low < self.t_high < 1.0):
            raise ThresholdConfigError("thresholds must satisfy 0 < t_low < t_high < 1")
        if self.platt_a <= 0:
            raise ThresholdConfigError("platt_a must be positive (higher score must mean more compatible)")
        return self


def load_params(path: Path | None = None, *, bundle: str | None = None) -> AIParams:
    """Load calibrated thresholds. If bundle is given, the file must be calibrated for that bundle.

    A file calibrated for one bundle is never used for another: that case raises ThresholdConfigError.
    """
    path = Path(path) if path else THRESHOLDS_PATH
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ThresholdConfigError(f"thresholds file not found: {path.name}. Run `python app.py ai-calibrate`.") from exc
    except (ValueError, OSError) as exc:
        raise ThresholdConfigError(f"thresholds file could not be read: {exc}") from exc
    if bundle is not None:
        if not raw.get("bundle"):
            raise ThresholdConfigError("thresholds file does not name a bundle; it cannot be used with a bundle")
        if raw.get("bundle") != bundle:
            raise ThresholdConfigError(f"thresholds were calibrated for bundle '{raw.get('bundle')}', not '{bundle}'. "
                                       f"No calibration exists for '{bundle}' yet. The run can still use the deterministic policy rules.")
    try:
        return AIParams(platt_a=float(raw["platt"]["a"]), platt_b=float(raw["platt"]["b"]),
                        t_low=float(raw["thresholds"]["t_low"]), t_high=float(raw["thresholds"]["t_high"]),
                        calibration_sha256=raw.get("calibration_sha256"), model_name=raw.get("model", "unnamed")).validate()
    except (KeyError, TypeError) as exc:
        raise ThresholdConfigError(f"thresholds file is missing a field: {exc}") from exc


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x)) if x >= 0 else math.exp(x) / (1.0 + math.exp(x))


class CompatibilityModel:
    """Scores purposes and fields. Stateless apart from a per-instance embedding cache."""

    def __init__(self, embedder, params: AIParams, *, model_name: str | None = None):
        self.embedder = embedder
        self.params = params.validate()
        self.model_name = model_name or params.model_name
        self._cache: dict[str, np.ndarray] = {}

    # ---- embeddings ------------------------------------------------------------------------
    def _embed(self, texts: list[str]) -> np.ndarray:
        missing = [t for t in dict.fromkeys(texts) if t not in self._cache]
        if missing:
            vecs = np.asarray(self.embedder.embed(missing), dtype=float)
            if vecs.ndim != 2 or vecs.shape[0] != len(missing) or not np.all(np.isfinite(vecs)):
                raise ValueError("embedding output has the wrong shape or contains non-finite values")
            norms = np.linalg.norm(vecs, axis=1, keepdims=True)
            vecs = vecs / np.where(norms == 0, 1.0, norms)
            for t, v in zip(missing, vecs):
                self._cache[t] = v
        return np.vstack([self._cache[t] for t in texts])

    # ---- scoring ---------------------------------------------------------------------------
    def score_purpose(self, purpose: str, allowed: dict, forbidden: dict) -> dict:
        """allowed/forbidden: {use: [aliases]}. Returns the raw score and the closest use on each side."""
        candidates = []  # (side, use, text)
        for side, mapping in (("allowed", allowed), ("forbidden", forbidden)):
            for use, aliases in mapping.items():
                for text in [use, *aliases]:
                    candidates.append((side, use, _humanize(text)))
        q = self._embed([purpose.strip().lower()])[0]
        C = self._embed([c[2] for c in candidates])
        sims = C @ q
        best = {"allowed": (-1.0, None), "forbidden": (-1.0, None)}
        for (side, use, _), s in zip(candidates, sims):
            if s > best[side][0]:
                best[side] = (float(s), use)
        raw = best["allowed"][0] - best["forbidden"][0]
        return {"compatibility_raw": round(raw, 6),
                "best_allowed": {"use": best["allowed"][1], "similarity": round(best["allowed"][0], 6)},
                "best_forbidden": {"use": best["forbidden"][1], "similarity": round(best["forbidden"][0], 6)}}

    def probability(self, raw: float) -> float:
        return sigmoid(self.params.platt_a * raw + self.params.platt_b)

    def label_for(self, p: float) -> str:
        if p >= self.params.t_high:
            return "COMPATIBLE"
        if p <= self.params.t_low:
            return "INCOMPATIBLE"
        return "UNCERTAIN"

    def risk_similarity(self, names: list[str], restricted: list[str]) -> dict:
        names = [n for n in names if n not in set(restricted)]
        if not names or not restricted:
            return {"value": None, "field": None, "restricted_match": None, "note": RISK_NOTE}
        R = self._embed([_humanize(r) for r in restricted])
        C = self._embed([_humanize(n) for n in names])
        sims = C @ R.T
        i, j = np.unravel_index(int(np.argmax(sims)), sims.shape)
        return {"value": round(float(sims[i, j]), 6), "field": names[i], "restricted_match": restricted[j],
                "note": RISK_NOTE}

    def assess(self, operation: dict, manifest: dict, policy: dict, columns) -> dict:
        """The AI assessment stored with each operation. Explains what was evaluated and the thresholds used."""
        aliases = policy.get("aliases") or {}
        allowed = {u: list((aliases.get("allowed") or {}).get(u, [])) for u in manifest.get("allowed_uses", [])}
        forbidden = {u: list((aliases.get("forbidden") or {}).get(u, [])) for u in manifest.get("forbidden_uses", [])}
        allowed.setdefault(manifest.get("approved_purpose", ""), [])  # dataset description as a candidate
        purpose = (operation.get("operation_purpose") or "").strip()
        base = {"model_version": MODEL_VERSION, "method": METHOD, "model": self.model_name,
                "evaluated": {"purpose": purpose or None,
                              "dataset_description": manifest.get("approved_purpose"),
                              "allowed_uses": list(manifest.get("allowed_uses", [])),
                              "forbidden_uses": list(manifest.get("forbidden_uses", [])),
                              "fields_checked": list(operation.get("fields_used") or [])
                              + ([operation["target"]] if operation.get("target") else []),
                              "target": operation.get("target")},
                "thresholds": {"t_low": self.params.t_low, "t_high": self.params.t_high,
                               "calibration_sha256": self.params.calibration_sha256},
                "advisory_only": False}
        if not purpose:
            return {**base, "status": "not_applicable", "label": None, "compatibility_p": None,
                    "compatibility_raw": None, "uncertain": True,
                    "risk": self.risk_similarity(list(operation.get("fields_used") or []), list(policy.get("restricted_fields") or [])),
                    "explanation": "No purpose was declared, so the AI model made no assessment."}
        try:
            s = self.score_purpose(purpose, allowed, forbidden)
        except Exception as exc:
            return {**base, "status": "unavailable", "label": None, "compatibility_p": None, "compatibility_raw": None,
                    "uncertain": True, "reason": type(exc).__name__,
                    "explanation": f"The AI model was unavailable ({type(exc).__name__}); the decision cannot rely on it."}
        p = self.probability(s["compatibility_raw"])
        label = self.label_for(p)
        risk = self.risk_similarity(list(operation.get("fields_used") or []) + ([operation["target"]] if operation.get("target") else []),
                                    list(policy.get("restricted_fields") or []))
        if label == "COMPATIBLE":
            text = (f"Closest to the allowed use '{s['best_allowed']['use']}' "
                    f"(similarity {s['best_allowed']['similarity']:.2f}); calibrated p(compatible) = {p:.2f} "
                    f"is at or above the acceptance threshold {self.params.t_high:.2f}.")
        elif label == "INCOMPATIBLE":
            text = (f"Closest to the forbidden use '{s['best_forbidden']['use']}' "
                    f"(similarity {s['best_forbidden']['similarity']:.2f}); calibrated p(compatible) = {p:.2f} "
                    f"is at or below the rejection threshold {self.params.t_low:.2f}.")
        else:
            text = (f"Calibrated p(compatible) = {p:.2f} lies between the thresholds {self.params.t_low:.2f} and "
                    f"{self.params.t_high:.2f}. The model does not decide this case; human review is needed.")
        return {**base, "status": "scored", "label": label, "compatibility_p": round(p, 4),
                "compatibility_raw": s["compatibility_raw"], "uncertain": label == "UNCERTAIN",
                "best_allowed": s["best_allowed"], "best_forbidden": s["best_forbidden"],
                "risk": risk, "explanation": text}

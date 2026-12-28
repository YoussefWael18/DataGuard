"""Task 1: which policy use does a free-text purpose mean? Answer, or abstain.

score(use) = cosine(purpose, use) + P(NLI: purpose entails "The data is used for <use>.")
             (the maximum over the use's own name and its aliases)
confidence = calibrated P(the top use is right), from the top score and its lead over the runner-up
Below the calibrated threshold the matcher abstains. Weights live in calibration.json and were fitted
on the dev domains only (see dataguard.evaluation.ai_evaluation).
"""
from __future__ import annotations

import math

import numpy as np

from .advisor import _check_text_only, _humanize


class PurposeMatcher:
    def __init__(self, encoder, nli, calibration: dict):
        self.encoder, self.nli = encoder, nli
        self.weights = calibration["weights"]          # intercept, top score, margin
        self.threshold = calibration["threshold"]
        self.nli_weight = calibration["nli_weight"]

    def scores(self, purpose: str, texts: list[str]) -> np.ndarray:
        vecs = self.encoder.embed([purpose] + texts)
        cosine = vecs[1:] @ vecs[0]
        if self.nli is None or not self.nli_weight:
            return cosine
        entail = self.nli.entailment([(f"The purpose is to {purpose}.", f"The data is used for {t}.") for t in texts])
        return cosine + self.nli_weight * entail

    def rank(self, purpose: str, uses: dict) -> list[dict]:
        """uses: {"allowed": {use: [aliases]}, "forbidden": {...}} -> uses sorted by score."""
        cands = [(side, use, _humanize(text)) for side in ("allowed", "forbidden")
                 for use, aliases in uses.get(side, {}).items() for text in [use, *aliases]]
        best: dict = {}
        if cands:
            for (side, use, _), s in zip(cands, self.scores(_humanize(purpose), [c[2] for c in cands])):
                best[(side, use)] = max(best.get((side, use), -9.0), float(s))
        return [{"side": k[0], "use": k[1], "score": round(v, 4)}
                for k, v in sorted(best.items(), key=lambda kv: -kv[1])]

    def confidence(self, ranking: list[dict]) -> float:
        top = ranking[0]["score"]
        margin = top - ranking[1]["score"] if len(ranking) > 1 else top
        b, w_top, w_margin = self.weights
        return 1 / (1 + math.exp(-(b + w_top * top + w_margin * margin)))

    def match(self, purpose: str, uses: dict) -> dict:
        purpose = _check_text_only([purpose], "purpose")[0].strip()
        if not purpose:
            return {"status": "no_purpose", "ranking": [], "confidence": None, "use": None, "side": None}
        ranking = self.rank(purpose, uses)
        if not ranking:
            return {"status": "abstain", "ranking": [], "confidence": None, "use": None, "side": None}
        conf = self.confidence(ranking)
        ok = conf >= self.threshold
        return {"status": "matched" if ok else "abstain", "ranking": ranking[:5], "confidence": round(conf, 4),
                "threshold": self.threshold, "use": ranking[0]["use"] if ok else None,
                "side": ranking[0]["side"] if ok else None}

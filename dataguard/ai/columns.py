"""Task 3: columns that look personal but are not declared sensitive or restricted.

Compares column *names* with short descriptions of personal-data categories. Values are never read.
The result is a note for the person who maintains the manifest. It never changes a decision.
"""
from __future__ import annotations

from .advisor import _check_text_only, _humanize

CATEGORIES = {
    "contact": ["email address", "phone number", "mail", "home address", "mobile"],
    "identifier": ["customer id", "national id number", "passport number", "full name", "user name", "plate number"],
    "financial": ["bank account number", "salary", "credit card number", "iban"],
    "health": ["medical diagnosis", "health condition", "prescription", "disability"],
    "location": ["gps location", "ip address", "postcode"],
    "protected trait": ["age", "gender", "religion", "nationality", "ethnicity", "political opinion"],
}


class ColumnFinder:
    def __init__(self, encoder, calibration: dict):
        self.encoder = encoder
        self.threshold = calibration["threshold"]
        self._names = [(c, t) for c, ts in CATEGORIES.items() for t in ts]
        self._vecs = encoder.embed([t for _, t in self._names])

    def score(self, columns: list[str]) -> list[dict]:
        columns = _check_text_only(list(columns), "columns")
        if not columns:
            return []
        sims = self.encoder.embed([_humanize(c) for c in columns]) @ self._vecs.T
        return [{"column": c, "category": self._names[int(r.argmax())][0], "similar_to": self._names[int(r.argmax())][1],
                 "similarity": round(float(r.max()), 4)} for c, r in zip(columns, sims)]

    def find(self, columns: list[str], declared) -> list[dict]:
        known = set(declared)
        return [s for s in self.score([c for c in columns if c not in known]) if s["similarity"] >= self.threshold]

"""The AI review of one operation: three small tasks, one structured answer.

Input : purpose text, policy use names and aliases, the operation's metadata, column names. Never row values.
Output: findings, plus `concerns` (what a person should look at) and `suggestions` (what a person may accept).
Whether a concern can affect the decision is decided in dataguard.ai.fusion, not here.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..core.utils import sha256_file
from ..policy.policy import effective_uses, normalize
from . import registry
from .behaviour import BehaviourChecker
from .columns import ColumnFinder
from .encoders import NLIEncoder, SentenceEncoder
from .purpose_matcher import PurposeMatcher

CALIBRATION = Path(__file__).with_name("calibration.json")


def policy_uses(manifest: dict, policy: dict) -> dict:
    """Effective uses with aliases, in the shape the matcher expects."""
    allowed, forbidden = effective_uses(manifest, policy)
    aliases = policy.get("aliases") or {}
    return {"allowed": {u: list((aliases.get("allowed") or {}).get(u, [])) for u in allowed},
            "forbidden": {u: list((aliases.get("forbidden") or {}).get(u, [])) for u in forbidden}}


class AIReviewer:
    def __init__(self, encoder, nli, calibration: dict, *, models: dict | None = None):
        self.purpose = PurposeMatcher(encoder, nli, calibration["purpose"])
        self.behaviour = BehaviourChecker(encoder, calibration["behaviour"])
        self.columns = ColumnFinder(encoder, calibration["columns"])
        self._models = models or {}

    def model_info(self) -> dict:
        return dict(self._models)

    def review(self, operation: dict, manifest: dict, policy: dict, columns: list[str]) -> dict:
        uses = policy_uses(manifest, policy)
        purpose = (operation.get("operation_purpose") or "").strip()
        match = self.purpose.match(purpose, uses)
        behaviour = self.behaviour.check(operation, uses)
        declared = set(manifest.get("sensitive_fields") or []) | set(policy.get("restricted_fields") or [])
        found = self.columns.find(list(columns), declared)
        used = set(operation.get("fields_used") or []) | {operation.get("target")}

        concerns, suggestions = [], []
        if match["side"] == "forbidden":
            concerns.append({"id": "AI1_FORBIDDEN_MEANING", "escalate": True, "confidence": match["confidence"],
                             "message": f"The purpose '{purpose}' reads like the forbidden use '{match['use']}'."})
        if behaviour["status"] == "mismatch" and match["side"] != "forbidden":
            near = behaviour["nearest_forbidden"]
            said = f"declares '{purpose}'" if purpose else "declares no purpose"
            concerns.append({"id": "AI2_BEHAVIOUR_MISMATCH", "escalate": True, "confidence": None,
                             "message": f"The operation {said}, but its outputs and columns look like "
                                        f"'{near['use']}'."})
        if behaviour["status"] == "unreadable" and match["side"] != "forbidden":
            concerns.append({"id": "AI4_UNREADABLE_METADATA", "escalate": True, "confidence": None,
                             "message": f"The names '{behaviour['description']}' do not resemble any policy use, so the "
                                        "declared purpose cannot be checked against what the operation does."})
        for c in (c for c in found if c["column"] in used):
            concerns.append({"id": "AI3_UNDECLARED_PERSONAL_COLUMN", "escalate": False, "confidence": c["similarity"],
                             "message": f"The column '{c['column']}' looks like personal data ({c['category']}) "
                                        "but the manifest does not list it as sensitive."})
        known = {normalize(x) for side in uses.values() for use, alts in side.items() for x in (use, *alts)}
        if match["side"] == "allowed" and normalize(purpose) not in known:
            suggestions.append({"id": "S1_ADD_ALIAS", "side": "allowed", "use": match["use"], "phrase": purpose,
                                "message": f"'{purpose}' is not in the policy, but it probably means the approved use '{match['use']}'. "
                                           "A reviewer can add it as an alias."})
        if not purpose and behaviour["status"] in ("consistent", "mismatch"):
            suggestions.append({"id": "S2_LIKELY_PURPOSE", "side": behaviour["nearest"]["side"],
                                "use": behaviour["nearest"]["use"], "phrase": None,
                                "message": f"No purpose was declared. The metadata is closest to "
                                           f"'{behaviour['nearest']['use']}'. Ask the owner."})
        return {"status": "reviewed", "purpose_match": match, "behaviour": behaviour, "undeclared_columns": found,
                "concerns": concerns, "suggestions": suggestions,
                "priority": "high" if any(c["escalate"] for c in concerns) else "medium" if concerns else "low",
                "inputs_seen": "purpose text, policy names, asset names, column names; no row values"}


def load_calibration(path: Path = CALIBRATION) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def default_reviewer(base: Path | None = None) -> AIReviewer:
    """Reviewer with the pinned local models. Raises AdvisorUnavailable if they are missing or altered."""
    encoder = SentenceEncoder(registry.verified_folder("sentence", base))
    nli = NLIEncoder(registry.verified_folder("nli", base))
    info = {k: {"name": m.name, "revision": m.revision, "sha256": m.files[0][2]} for k, m in registry.MODELS.items()}
    info["calibration_sha256"] = sha256_file(CALIBRATION)
    return AIReviewer(encoder, nli, load_calibration(), models=info)

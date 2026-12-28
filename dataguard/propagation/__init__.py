"""Purpose taint: the core method."""
from .ancestry import nearest_root, policy_path, restrictive_ancestor, restrictive_sources
from .detector import detect_propagated
from .policy_state import diff_policies, effective_policy, policy_hash_of, purpose_id
from .revocation import replay_policy_change
from .taint import TaintRecord, TaintStore, build_taints, combine, root_record

__all__ = ["TaintRecord", "TaintStore", "build_taints", "combine", "detect_propagated", "diff_policies",
           "effective_policy", "nearest_root", "policy_hash_of", "policy_path", "purpose_id",
           "replay_policy_change", "restrictive_ancestor", "restrictive_sources", "root_record"]

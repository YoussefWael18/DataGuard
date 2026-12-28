"""Operation specs, cleaning and the small analytics they run."""
from .cleaning import clean_data
from .executor import compute_output, run_operation_work
from .spec import KNOWN_EXECUTORS, KNOWN_KINDS, OperationSpec, OperationSpecError
from .tracked_frame import TrackedFrame

__all__ = ["KNOWN_EXECUTORS", "KNOWN_KINDS", "OperationSpec", "OperationSpecError", "TrackedFrame", "clean_data",
           "compute_output", "run_operation_work"]

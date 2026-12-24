"""sift-eval: portable, contract-first AI and agent evaluation framework."""

__version__ = "0.2.1"

from sift_eval.models import InfraError, TargetOutput, TraceRecorder, TrialContext
from sift_eval.runner import RunSummary, run_suite

__all__ = [
    "InfraError",
    "RunSummary",
    "TargetOutput",
    "TraceRecorder",
    "TrialContext",
    "__version__",
    "run_suite",
]

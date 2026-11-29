"""Framework-owned Change Scope proposal contracts and pipeline."""

from .contract import (
    ChangeScopeContext,
    LifecycleError,
    LifecycleState,
    ScopeProposal,
    SourceRef,
)

__all__ = [
    "ChangeScopeContext",
    "LifecycleError",
    "LifecycleState",
    "ScopeProposal",
    "SourceRef",
]
from .contract import *
from .prepare import prepare_scope, prefill
from .validate import validate_proposal
from .draft import draft_scope_batch
from .writer import build_scope_docx

__all__ = ["prepare_scope", "prefill", "validate_proposal", "draft_scope_batch", "build_scope_docx"]

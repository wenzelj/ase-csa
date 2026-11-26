"""Deterministic preparation and prefill for Change Scope proposals."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .contract import ChangeScopeContext, LifecycleState, ScopeProposal, ScopeItem, SourceRef
from .sources import build_context
from .template_manifest import build_template_manifest


def prepare_scope(*, project: Mapping[str, Any], environment: str | None,
                  template_path: str | Path, source_document: str | Path | None = None,
                  facts: Mapping[str, Any] | None = None,
                  open_questions: list[Mapping[str, Any]] | None = None,
                  source_refs: list[SourceRef] | None = None) -> tuple[ScopeProposal | None, dict[str, Any]]:
    """Prepare a proposal without model calls or document mutation."""
    if not environment:
        return None, {"status": "BLOCKED", "diagnostics": [{"code": "ENVIRONMENT_REQUIRED", "message": "select UAT or PRD"}]}
    context, result = build_context(project=project, environment=environment, template_path=template_path,
                                    source_document=source_document, facts=facts,
                                    open_questions=open_questions, source_refs=source_refs)
    if context is None:
        return None, result
    manifest = build_template_manifest(context.template_path)
    diagnostics = list(context.diagnostics)
    required = ("host_groups", "document_owner")
    missing = [field for field in required if field not in context.facts]
    if missing:
        diagnostics.append({"code": "MISSING_PROJECT_INPUT", "message": "missing: " + ", ".join(missing)})
    proposal = ScopeProposal(project_key=context.project_key, environment=context.environment,
                             system_name=context.system_name, source_hash=context.source_hash,
                             template_hash=context.template_hash, host_groups=context.host_groups,
                             open_items=context.open_items,
                             document_fields=dict(context.facts))
    # Preparation creates a reviewable catalogue skeleton. These are not
    # invented recommendations: each item remains Decision required and is
    # carried forward for human review before issue.
    source = SourceRef("CSA", "registered current-state assessment", context.source_document,
                       status="VERIFIED", anchor="working document")
    standard_ids = ("UR1.1", "UR1.2", "UR1.3", "UR3.1", "UR3.2", "UR3.3", "UR3.4", "UR3.5",
                    *[f"SR{i}" for i in range(1, 12)])
    proposal.items = [ScopeItem(item_id=item_id, title=item_id, applicability="Decision required",
                                reason="Applicability requires project and technical review.",
                                source_refs=(source,), decision_required=True) for item_id in standard_ids]
    proposal.state = LifecycleState.NEEDS_INPUTS if diagnostics else LifecycleState.READY_TO_DRAFT
    status = "NEEDS_INPUTS" if diagnostics else "READY"
    return proposal, {"status": status, "diagnostics": diagnostics, "manifest": manifest.to_dict(),
                      "context": context.to_dict(), "proposal": proposal.to_dict()}


def prefill(context: ChangeScopeContext, *, facts: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return deterministic document fields with source provenance preserved."""
    values = dict(context.facts)
    values.update(facts or {})
    values.setdefault("system_name", context.system_name)
    values.setdefault("environment", context.environment)
    values.setdefault("source_document", context.source_document)
    values.setdefault("source_hash", context.source_hash)
    values.setdefault("template_hash", context.template_hash)
    return {"fields": values, "source_refs": [ref.to_dict() for ref in context.source_refs],
            "open_items": [item.to_dict() for item in context.open_items]}

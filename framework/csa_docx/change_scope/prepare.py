"""Deterministic preparation and prefill for Change Scope proposals."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .contract import (ChangeScopeContext, LifecycleState, ProjectInput, ScopeProposal,
                       ScopeItem, SourceRef)
from .draft import build_open_items, map_catalogue_items
from .sources import build_context
from .template_manifest import build_template_manifest


def prepare_scope(*, project: Mapping[str, Any], environment: str | None,
                  template_path: str | Path, source_document: str | Path | None = None,
                  facts: Mapping[str, Any] | None = None,
                  open_questions: list[Mapping[str, Any]] | None = None,
                  source_refs: list[SourceRef] | None = None,
                  project_inputs: Mapping[str, Any] | list[Mapping[str, Any]] | None = None
                  ) -> tuple[ScopeProposal | None, dict[str, Any]]:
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
    input_values = project_inputs
    if input_values is None:
        input_values = project.get("project_inputs")
    inputs = _project_inputs(input_values, context.facts)
    missing = [item.field_name for item in inputs
               if item.required_for_build and item.decision_status != "provided"]
    if missing:
        diagnostics.append({"code": "MISSING_PROJECT_INPUT", "message": "missing: " + ", ".join(missing),
                            "fields": missing})
    controls = {item.field_name: item.value for item in inputs
                if item.field_name in _PROJECT_CONTROL_FIELDS and item.decision_status == "provided"}
    document_fields = dict(context.facts)
    document_fields.update(controls)
    proposal = ScopeProposal(project_key=context.project_key, environment=context.environment,
                             system_name=context.system_name, source_hash=context.source_hash,
                             template_hash=context.template_hash, host_groups=context.host_groups,
                             open_items=context.open_items, project_inputs=inputs,
                             document_fields=document_fields)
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
    proposal = map_catalogue_items(context, proposal)
    build_open_items(context, proposal)
    proposal.state = LifecycleState.NEEDS_INPUTS if diagnostics else LifecycleState.DRAFT_READY
    status = "NEEDS_INPUTS" if diagnostics else "READY"
    return proposal, {"status": status, "diagnostics": diagnostics, "manifest": manifest.to_dict(),
                      "context": context.to_dict(), "proposal": proposal.to_dict()}


_PROJECT_CONTROL_FIELDS = frozenset({
    "document_owner", "document_reviewer", "document_reviewers", "document_approver",
    "document_approvers", "programme", "status", "distribution",
})
_REQUIRED_PROJECT_FIELDS = ("document_owner", "document_reviewer", "document_approver")
_MISSING_VALUE = "TBC — project input required"


def _project_inputs(values: Mapping[str, Any] | list[Mapping[str, Any]] | None,
                    facts: Mapping[str, Any]) -> list[ProjectInput]:
    """Normalise explicit project controls without treating them as evidence."""
    if values is None:
        return [ProjectInput(name, facts.get(name) or _MISSING_VALUE,
                             "CSA fact; project input not supplied", name == "document_owner",
                             "provided" if facts.get(name) else "missing")
                for name in _REQUIRED_PROJECT_FIELDS]
    records = []
    if isinstance(values, Mapping):
        records = [{"field_name": name, "value": value} for name, value in values.items()]
    else:
        records = list(values)
    by_name: dict[str, ProjectInput] = {}
    for record in records:
        if not isinstance(record, Mapping):
            continue
        name = str(record.get("field_name", record.get("name", "")))
        if not name:
            continue
        value = record.get("value")
        required = bool(record.get("required_for_build", name in _REQUIRED_PROJECT_FIELDS))
        status = str(record.get("decision_status") or ("provided" if value not in (None, "") else "missing"))
        by_name[name] = ProjectInput(name, value if value not in (None, "") else _MISSING_VALUE,
                                     record.get("provenance", "project-input"), required, status)
    for name in _REQUIRED_PROJECT_FIELDS:
        if name not in by_name:
            by_name[name] = ProjectInput(name, _MISSING_VALUE, "project-input", True, "missing")
    return [by_name[name] for name in sorted(by_name)]


def prefill(context: ChangeScopeContext, *, facts: Mapping[str, Any] | None = None,
            project_inputs: Mapping[str, Any] | list[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """Return deterministic document fields with source provenance preserved."""
    values = dict(context.facts)
    values.update(facts or {})
    inputs = _project_inputs(project_inputs, values)
    values.update({item.field_name: item.value for item in inputs
                   if item.field_name in _PROJECT_CONTROL_FIELDS and item.decision_status == "provided"})
    values.setdefault("system_name", context.system_name)
    values.setdefault("environment", context.environment)
    values.setdefault("source_document", context.source_document)
    values.setdefault("source_hash", context.source_hash)
    values.setdefault("template_hash", context.template_hash)
    return {"fields": values, "project_inputs": [item.to_dict() for item in inputs],
            "source_refs": [ref.to_dict() for ref in context.source_refs],
            "open_items": [item.to_dict() for item in context.open_items]}

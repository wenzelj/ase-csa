"""Bounded ChangeScope drafting contract; model transport is supplied by caller."""
from __future__ import annotations
from typing import Any, Callable, Mapping
from .contract import (ChangeScopeContext, ScopeProposal, ScopeItem, SourceRef,
                       LifecycleState, ResolvedSection)


def _resolution(section: str, values: Any, refs: list[SourceRef],
                decisions: list[dict[str, Any]]) -> dict[str, Any]:
    return ResolvedSection(section, values, tuple(refs), tuple(decisions)).to_dict()


def _fact_values(context: ChangeScopeContext, group: str) -> list[Any]:
    return [fact.value for fact in context.fact_groups.get(group, ())
            if fact.value is not None and fact.name != "unknown"]


def _fact_refs(context: ChangeScopeContext, group: str) -> list[SourceRef]:
    refs: list[SourceRef] = []
    for fact in context.fact_groups.get(group, ()):
        refs.extend(fact.source_refs)
    return refs


def _project_values(proposal: ScopeProposal | Mapping[str, Any] | None) -> dict[str, Any]:
    if proposal is None:
        return {}
    if isinstance(proposal, Mapping):
        return {str(name): value for name, value in proposal.items()}
    return {item.field_name: item.value for item in proposal.project_inputs
            if item.decision_status == "provided" and item.value not in (None, "")}


def _missing(field: str, question: str) -> dict[str, str]:
    return {"field": field, "question": question, "status": "decision-required"}


def _dependency_names(context: ChangeScopeContext) -> set[str]:
    names = {str(fact.name) for fact in context.fact_groups.get("dependencies", ())
             if fact.name != "unknown"}
    values = context.facts.get("dependencies", ())
    if isinstance(values, Mapping):
        values = [{"name": name} for name in values]
    for value in values or ():
        if isinstance(value, Mapping):
            name = value.get("name") or value.get("id")
        else:
            name = value
        if name:
            names.add(str(name))
    return names


def resolve_document_control(context: ChangeScopeContext,
                             proposal: ScopeProposal | None = None) -> dict[str, Any]:
    """Resolve document controls from context identity and labelled inputs."""
    inputs = _project_values(proposal)
    values = {"system_name": context.system_name, "environment": context.environment}
    values.update({name: inputs[name] for name in
                   ("document_owner", "document_reviewer", "document_reviewers",
                    "document_approver", "document_approvers", "programme",
                    "status", "distribution") if name in inputs})
    refs = _fact_refs(context, "identity") + list(context.source_refs)
    decisions = []
    for field in ("document_owner", "document_reviewer", "document_approver"):
        if not values.get(field):
            decisions.append(_missing(field, f"Confirm {field.replace('_', ' ')}."))
    return _resolution("document-control", values, refs, decisions)


def resolve_executive_summary(context: ChangeScopeContext,
                              proposal: ScopeProposal | None = None) -> dict[str, Any]:
    """Resolve only evidenced current-state summary values."""
    groups = list(context.host_groups)
    dependencies = _fact_values(context, "dependencies")
    if not dependencies:
        raw_dependencies = context.facts.get("dependencies", ())
        dependencies = list(raw_dependencies.values()) if isinstance(raw_dependencies, Mapping) else list(raw_dependencies or ())
    values = {"system_name": context.system_name, "environment": context.environment,
              "host_count": sum(len(group.hosts) for group in groups),
              "sites": sorted({group.site for group in groups if group.site}),
              "host_group_ids": [group.group_id for group in groups],
              "dependencies": dependencies,
              "current_state": dict(context.facts.get("executive_summary", {}))
              if isinstance(context.facts.get("executive_summary"), Mapping) else {}}
    refs = list(context.source_refs)
    refs.extend(ref for group in groups for ref in group.source_refs)
    refs.extend(_fact_refs(context, "dependencies"))
    decisions = []
    if not groups:
        decisions.append(_missing("host_groups", "Confirm the in-scope host groups."))
    if not dependencies:
        decisions.append(_missing("dependencies", "Confirm assessed dependencies or record that none are evidenced."))
    return _resolution("executive-summary", values, refs, decisions)


def resolve_host_groups(context: ChangeScopeContext) -> dict[str, Any]:
    """Resolve the CSA-derived host-group table without adding host claims."""
    groups = [group.to_dict() for group in context.host_groups]
    refs = [ref for group in context.host_groups for ref in group.source_refs]
    decisions = []
    if not groups:
        decisions.append(_missing("host_groups", "Confirm the accepted owned host groups."))
    for group in context.host_groups:
        if not group.hosts:
            decisions.append(_missing(group.group_id, f"Confirm hosts in host group {group.group_id}."))
    return _resolution("host-groups", groups, refs, decisions)


def resolve_scope_item(context: ChangeScopeContext, item: ScopeItem | str,
                       proposal: ScopeProposal | None = None) -> dict[str, Any]:
    """Resolve one catalogue item, retaining unresolved dependency decisions."""
    if isinstance(item, str):
        if proposal is None:
            raise ValueError("scope item ID requires a proposal")
        matches = [candidate for candidate in proposal.items if candidate.item_id == item]
        if not matches:
            raise ValueError(f"unknown scope item: {item}")
        item = matches[0]
    values = item.to_dict()
    refs = list(item.source_refs)
    known_dependencies = _dependency_names(context)
    decisions = []
    for dependency in item.depends_on:
        if dependency not in known_dependencies:
            decisions.append(_missing("dependency:" + dependency,
                                      f"Confirm dependency {dependency} for {item.item_id}."))
    if item.decision_required:
        decisions.append(_missing("applicability", f"Confirm applicability for {item.item_id}."))
    return _resolution("scope-item", values, refs, decisions)


def resolve_appendix_traceability(context: ChangeScopeContext,
                                  proposal: ScopeProposal | None = None) -> dict[str, Any]:
    """Resolve catalogue-to-CSA traceability from item and rating evidence."""
    items = proposal.items if proposal is not None else []
    values = [{"item_id": item.item_id, "sep_ids": list(item.sep_ids),
               "source_refs": [ref.to_dict() for ref in item.source_refs]}
              for item in items]
    refs = [ref for item in items for ref in item.source_refs]
    refs.extend(_fact_refs(context, "csa_ratings"))
    decisions = []
    for item in items:
        if not item.sep_ids:
            decisions.append(_missing("sep_ids:" + item.item_id,
                                      f"Confirm CSA SEP traceability for {item.item_id}."))
    return _resolution("appendix-traceability", values, refs, decisions)

def _refs(values: list[Mapping[str, Any]], allowed: set[str]) -> tuple[SourceRef, ...]:
    result = []
    for value in values:
        ids = tuple(value.get("evidence_ids", ()))
        if any(item not in allowed for item in ids):
            raise ValueError("unsupported evidence reference")
        result.append(SourceRef(kind=str(value["kind"]), label=str(value["label"]), source=str(value["source"]),
                                evidence_ids=ids, anchor=value.get("anchor"), status=value.get("status"),
                                excerpt=value.get("excerpt")))
    return tuple(result)

def draft_scope_batch(context: ChangeScopeContext, proposal: ScopeProposal, batch: str,
                      model: Callable[[Mapping[str, Any]], Mapping[str, Any]],
                      *, allowed_evidence_ids: set[str] | None = None) -> ScopeProposal:
    """Ask a caller-provided model for one bounded JSON batch, never a DOCX."""
    allowed = allowed_evidence_ids or {eid for ref in context.source_refs for eid in ref.evidence_ids}
    proposal.transition(LifecycleState.DRAFTING)
    payload = model({"batch": batch, "context": context.to_dict(), "proposal": proposal.to_dict()})
    if not isinstance(payload, Mapping) or payload.get("batch") not in (None, batch):
        proposal.state = LifecycleState.FAILED
        raise ValueError("malformed ChangeScope draft output")
    for raw in payload.get("items", []):
        item = ScopeItem(item_id=str(raw["item_id"]), title=str(raw["title"]),
                         applicability=str(raw.get("applicability", "Decision required")),
                         reason=str(raw.get("reason", "")), sep_ids=tuple(raw.get("sep_ids", ())),
                         host_groups=tuple(raw.get("host_groups", ())), depends_on=tuple(raw.get("depends_on", ())),
                         option=raw.get("option"), task=tuple(raw.get("task", ())), why=tuple(raw.get("why", ())),
                         outcome=tuple(raw.get("outcome", ())), effort=str(raw.get("effort", "")),
                         operational_impact=str(raw.get("operational_impact", "")),
                         stakeholders=tuple(raw.get("stakeholders", ())),
                         source_refs=_refs(list(raw.get("source_refs", ())), allowed),
                         decision_required=bool(raw.get("decision_required", True)))
        proposal.items = [old for old in proposal.items if old.item_id != item.item_id] + [item]
    proposal.document_fields.update(dict(payload.get("document_fields", {})))
    proposal.transition(LifecycleState.DRAFT_READY)
    return proposal

"""Bounded ChangeScope drafting contract; model transport is supplied by caller."""
from __future__ import annotations
from typing import Any, Callable, Mapping
from .contract import ChangeScopeContext, ScopeProposal, ScopeItem, SourceRef, LifecycleState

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

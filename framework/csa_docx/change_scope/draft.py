"""Bounded ChangeScope drafting contract; model transport is supplied by caller."""
from __future__ import annotations
from datetime import datetime, timezone
import uuid
import re
from typing import Any, Callable, Mapping
from .contract import (ChangeScopeContext, ScopeProposal, ScopeItem, SourceRef,
                       LifecycleState, ResolvedSection, OpenItem)
from .template_manifest import scan_output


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


def _open_item_id(question: str, item_id: str = "") -> str:
    """Give an open question a stable, human-readable affected-item prefix."""
    return f"[{item_id}] {question}" if item_id and f"[{item_id}]" not in question else question


def _open_item_key(question: str) -> str:
    return " ".join(re.sub(r"^\[[^]]+\]\s*", "", question).casefold().split())


def _record_values(context: ChangeScopeContext, *names: str) -> list[Any]:
    values: list[Any] = []
    for name in names:
        values.extend(context.fact_groups.get(name, ()) or ())
        value = context.facts.get(name)
        if isinstance(value, (list, tuple)):
            values.extend(value)
        elif value is not None:
            values.append(value)
    return values


def build_open_items(context: ChangeScopeContext, proposal: ScopeProposal | None = None,
                     *, template_text: str = "") -> list[OpenItem]:
    """Build the review queue for unresolved Change Scope decisions.

    Existing items are retained, including closed items.  New questions are
    deterministic and consolidated so repeated prepare runs do not multiply
    the queue.
    """
    existing = list(context.open_items)
    if proposal is not None:
        existing.extend(proposal.open_items)
    by_key: dict[str, OpenItem] = {}
    for item in existing:
        by_key.setdefault(_open_item_key(item.question), item)

    def add(question: str, *, item_id: str = "", owner: str = "Project owner",
            status: str = "open", refs: tuple[SourceRef, ...] = ()) -> None:
        question = _open_item_id(question, item_id)
        key = _open_item_key(question)
        if key in by_key:
            old = by_key[key]
            if old.status.casefold() == "closed":
                return
            ids = []
            for value in (old.question, question):
                match = re.match(r"^\[([^]]+)\]\s*", value)
                if match:
                    ids.extend(part.strip() for part in match.group(1).split(","))
            prefix = f"[{','.join(dict.fromkeys(ids))}] " if ids else ""
            body = re.sub(r"^\[[^]]+\]\s*", "", old.question)
            by_key[key] = OpenItem(prefix + body, old.owner or owner, old.status,
                                   old.source_refs or refs)
        else:
            by_key[key] = OpenItem(question, owner, status, refs)

    inputs = proposal.project_inputs if proposal is not None else []
    for value in inputs:
        if value.required_for_build and value.decision_status.casefold() not in {"provided", "closed"}:
            add(f"Confirm project input {value.field_name}.", owner="Project owner")

    items = proposal.items if proposal is not None else []
    known_dependencies = _dependency_names(context)
    for item in items:
        if item.decision_required or item.applicability.casefold().startswith("decision required"):
            add(f"Confirm catalogue applicability for {item.item_id} (Applies or N/A).",
                item_id=item.item_id, owner=item.stakeholders[0] if item.stakeholders else "Technical owner")
        for dependency in item.depends_on:
            if dependency not in known_dependencies:
                add(f"Confirm dependency {dependency} for {item.item_id}.", item_id=item.item_id,
                    owner=item.stakeholders[0] if item.stakeholders else "Technical owner")
        if not item.effort:
            add("Provide the delivery effort estimate.", item_id=item.item_id,
                owner=item.stakeholders[0] if item.stakeholders else "Delivery owner")
        if not any(token in item.operational_impact.casefold() for token in ("outage", "downtime", "none")):
            add("Confirm outage or downtime requirement.", item_id=item.item_id,
                owner=item.stakeholders[0] if item.stakeholders else "Operations owner")

    text = template_text or str(context.facts.get("template_text", ""))
    if text:
        for placeholder in scan_output(text)["placeholders"]:
            add(f"Resolve template placeholder {placeholder}.", owner="Document owner")

    discovery = _record_values(context, "csa_discovery_required", "discovery_required",
                               "CSA Discovery Required")
    for record in discovery:
        if isinstance(record, dict):
            question = str(record.get("question") or record.get("description") or record.get("name") or "Complete CSA Discovery Required record.")
            owner = str(record.get("owner") or "Discovery owner")
            item_id = str(record.get("item_id") or record.get("affected_item_id") or "")
            status = str(record.get("status") or "open")
            refs = tuple(record.get("source_refs", ()))
        else:
            question, owner, item_id, status, refs = str(record), "Discovery owner", "", "open", ()
        if status.casefold() != "closed":
            add(question, item_id=item_id, owner=owner, status=status, refs=refs)

    result = list(by_key.values())
    if proposal is not None:
        proposal.open_items = result
    return result


def _verified_dependency(fact: Any) -> bool:
    """Only source-checked dependency facts may create system-specific items."""
    return (getattr(fact, "status", "").casefold() == "verified" and
            bool(getattr(fact, "source_refs", ())) and
            all((ref.status or "").casefold() == "verified" for ref in fact.source_refs))


def _accepted_host_groups(context: ChangeScopeContext, values: Any) -> tuple[tuple[str, ...], bool]:
    """Return requested group IDs only when every ID is an accepted CSA group."""
    if isinstance(values, str):
        values = (values,)
    requested = tuple(str(value) for value in (values or ()) if str(value))
    accepted = {group.group_id for group in context.host_groups}
    if not requested or any(group_id not in accepted for group_id in requested):
        return (), False
    return tuple(dict.fromkeys(requested)), True


def _requires_host_group_decision(applicability: str, host_groups: tuple[str, ...]) -> bool:
    return applicability.casefold().startswith("applies") and not host_groups


def map_catalogue_items(context: ChangeScopeContext,
                        proposal: ScopeProposal) -> ScopeProposal:
    """Join CSA ratings and verified dependencies to the catalogue skeleton.

    Unmapped standard items remain decision-required.  New SR12+ items are
    created only from verified ``SourceFact`` dependency rows; free-form
    values in ``context.facts`` are deliberately not eligible.
    """
    mappings = context.facts.get("catalogue_mappings", ())
    by_item: dict[str, dict[str, Any]] = {}
    for mapping in mappings or ():
        if isinstance(mapping, Mapping) and mapping.get("item_id"):
            record = dict(mapping)
            requirement_ids = record.get("requirement_ids",
                                        record.get("requirement_id", record.get("sep_ids", ())))
            if isinstance(requirement_ids, str):
                requirement_ids = (requirement_ids,)
            record["requirement_ids"] = tuple(str(req) for req in (requirement_ids or ()) if req)
            record.setdefault("sep_ids", record["requirement_ids"])
            by_item[str(mapping["item_id"])] = record
    for fact in context.fact_groups.get("csa_ratings", ()):
        if not isinstance(fact.value, Mapping):
            continue
        value = fact.value
        item_ids = value.get("catalogue_items", value.get("catalogue_item", value.get("item_id", ())))
        if isinstance(item_ids, str):
            item_ids = (item_ids,)
        for item_id in item_ids or ():
            rating = str(value.get("rating", ""))
            requirement_ids = value.get("requirement_ids", value.get("requirement_id", fact.name))
            if isinstance(requirement_ids, str):
                requirement_ids = (requirement_ids,)
            requirement_ids = tuple(str(req) for req in (requirement_ids or ()) if req)
            by_item.setdefault(str(item_id), {
                "item_id": str(item_id),
                "applicability": "N/A: CSA rating is Not Applicable" if rating.casefold() in {"n/a", "not applicable"} else "Applies",
                "reason": f"CSA requirement {fact.name} is rated {rating}." if rating else f"CSA requirement {fact.name} is mapped.",
                "section": str(value.get("section") or value.get("section_id") or ""),
                "rating": rating,
                "requirement_ids": requirement_ids,
                "sep_ids": requirement_ids,
                "source_refs": fact.source_refs,
                "decision_required": False,
            })

    updated: list[ScopeItem] = []
    for item in proposal.items:
        mapping = by_item.get(item.item_id)
        if not mapping:
            host_groups, mapped = _accepted_host_groups(context, item.host_groups)
            decision_required = item.decision_required or _requires_host_group_decision(
                item.applicability, host_groups)
            applicability = "Decision required" if decision_required and item.applicability.casefold().startswith("applies") else item.applicability
            reason = item.reason
            if item.applicability.casefold().startswith("applies") and not mapped:
                reason = (reason + " " if reason else "") + \
                    "Confirm the applicable accepted CSA host groups."
            if not item.sep_ids:
                reason = (reason + " " if reason else "") + \
                    "CSA traceability is unknown; confirm the requirement reference."
            updated.append(ScopeItem(
                **{**item.__dict__, "applicability": applicability, "host_groups": host_groups,
                   "reason": reason, "decision_required": decision_required}))
            continue
        raw_refs = tuple(mapping.get("source_refs", ())) or item.source_refs
        refs = tuple(ref if isinstance(ref, SourceRef) else SourceRef(
            kind=str(ref["kind"]), label=str(ref["label"]), source=str(ref["source"]),
            evidence_ids=tuple(ref.get("evidence_ids", ())), anchor=ref.get("anchor"),
            status=ref.get("status"), excerpt=ref.get("excerpt")) for ref in raw_refs)
        applicability = str(mapping.get("applicability", item.applicability))
        host_groups, mapped = _accepted_host_groups(
            context, mapping.get("host_groups", item.host_groups))
        decision_required = bool(mapping.get("decision_required", False))
        reason = str(mapping.get("reason", item.reason))
        if applicability.casefold().startswith("applies") and not mapped:
            decision_required = True
            applicability = "Decision required"
            reason = (reason + " " if reason else "") + \
                "Confirm the applicable accepted CSA host groups."
        sep_ids = tuple(str(value) for value in mapping.get("sep_ids", item.sep_ids) if value)
        updated.append(ScopeItem(
            **{**item.__dict__, "applicability": applicability,
               "reason": reason,
               "sep_ids": sep_ids,
               "host_groups": host_groups,
               "source_refs": refs,
               "decision_required": decision_required}))

    next_id = 12
    for fact in context.fact_groups.get("dependencies", ()):
        if not _verified_dependency(fact):
            continue
        value = fact.value if isinstance(fact.value, Mapping) else {}
        dependency = str(value.get("name") or fact.name)
        mapped_to = value.get("catalogue_item") or value.get("item_id")
        if mapped_to or dependency in {dep for item in updated for dep in item.depends_on}:
            continue
        while f"SR{next_id}" in {item.item_id for item in updated}:
            next_id += 1
        host_groups, mapped = _accepted_host_groups(context, value.get("host_groups", ()))
        applicability = "Applies" if mapped else "Decision required"
        reason = f"Verified dependency {dependency} is outside SR1-SR11."
        if not mapped:
            reason += " Confirm the applicable accepted CSA host groups."
        updated.append(ScopeItem(
            item_id=f"SR{next_id}", title=dependency, applicability=applicability,
            reason=reason, host_groups=host_groups, depends_on=(dependency,),
            operational_impact=str(value.get("operational_impact", "")),
            stakeholders=tuple(value.get("stakeholders", ())), source_refs=fact.source_refs,
            decision_required=not mapped))
        next_id += 1
    proposal.items = updated
    proposal.traceability = []
    for item in proposal.items:
        mapping = by_item.get(item.item_id, {})
        refs = [ref.to_dict() for ref in item.source_refs]
        proposal.traceability.append({
            "item_id": item.item_id,
            "section": str(mapping.get("section") or ""),
            "requirement_ids": list(mapping.get("requirement_ids", item.sep_ids)),
            "sep_ids": list(item.sep_ids),
            "rating": mapping.get("rating"),
            "source_refs": refs,
            "status": "MAPPED" if item.sep_ids else "UNKNOWN",
            "decision_required": item.decision_required or not item.sep_ids,
        })
    return proposal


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
    operational = resolve_operational_dependencies(context)
    values = {"system_name": context.system_name, "environment": context.environment,
              "host_count": sum(len(group.hosts) for group in groups),
              "sites": sorted({group.site for group in groups if group.site}),
              "host_group_ids": [group.group_id for group in groups],
              "dependencies": dependencies,
              "current_state": dict(context.facts.get("executive_summary", {}))
              if isinstance(context.facts.get("executive_summary"), Mapping) else {}}
    values["operational_dependencies"] = operational["values"]
    refs = list(context.source_refs)
    refs.extend(ref for group in groups for ref in group.source_refs)
    refs.extend(_fact_refs(context, "dependencies"))
    decisions = []
    if not groups:
        decisions.append(_missing("host_groups", "Confirm the in-scope host groups."))
    if not dependencies:
        decisions.append(_missing("dependencies", "Confirm assessed dependencies or record that none are evidenced."))
    return _resolution("executive-summary", values, refs, decisions)


def resolve_operational_dependencies(context: ChangeScopeContext) -> dict[str, Any]:
    """Resolve CSA-derived operational services without inventing gaps."""
    names = ("dns", "time_synchronisation", "identity", "monitoring", "backup",
             "remote_access", "enterprise_services")
    values: dict[str, Any] = {}
    refs: list[SourceRef] = []
    decisions: list[dict[str, Any]] = []
    for name in names:
        facts = [fact for fact in context.fact_groups.get(name, ()) if fact.name != "unknown"]
        values[name] = [fact.to_dict() for fact in facts]
        refs.extend(ref for fact in facts for ref in fact.source_refs)
        if not facts or all(fact.value in (None, "") for fact in facts):
            decisions.append(_missing(name, f"Confirm {name.replace('_', ' ')}; the CSA does not establish it."))
    return _resolution("operational-dependencies", values, refs, decisions)


# Kept as a descriptive alias for callers that use the CSA terminology.
resolve_operational_facts = resolve_operational_dependencies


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
               "section": next((row.get("section", "") for row in proposal.traceability
                                if row.get("item_id") == item.item_id), ""),
               "requirement_ids": next((row.get("requirement_ids", list(item.sep_ids))
                                        for row in proposal.traceability
                                        if row.get("item_id") == item.item_id), list(item.sep_ids)),
               "rating": next((row.get("rating") for row in proposal.traceability
                               if row.get("item_id") == item.item_id), None),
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

def _refs(values: list[Mapping[str, Any]], allowed: set[str],
          authoritative: Mapping[str, SourceRef] | None = None) -> tuple[SourceRef, ...]:
    result = []
    for value in values:
        ids = tuple(value.get("evidence_ids", ()))
        if any(item not in allowed for item in ids):
            raise ValueError("unsupported evidence reference")
        if authoritative and ids:
            references = {authoritative.get(item) for item in ids}
            if None in references or len(references) != 1:
                raise ValueError("unsupported evidence reference")
            result.append(next(iter(references)))
            continue
        result.append(SourceRef(kind=str(value["kind"]), label=str(value["label"]), source=str(value["source"]),
                                evidence_ids=ids, anchor=value.get("anchor"), status=None,
                                excerpt=value.get("excerpt")))
    return tuple(result)


def _draft_input(context: ChangeScopeContext, proposal: ScopeProposal,
                 batch: str, allowed: set[str]) -> dict[str, Any]:
    """Build the smallest model input for one ChangeScope item batch."""
    batch_key = batch.casefold().strip()
    selected = [item for item in proposal.items if (
        item.item_id.casefold() == batch_key or
        item.item_id.casefold().startswith(batch_key + ".") or
        (not batch_key[-1:].isdigit() and item.item_id.casefold().startswith(batch_key)))]
    selected_ids = {eid for item in selected for ref in item.source_refs
                    for eid in ref.evidence_ids}
    refs = [ref for ref in context.source_refs
            if not ref.evidence_ids or selected_ids.intersection(ref.evidence_ids)]
    groups: dict[str, list[dict[str, Any]]] = {}
    for name, facts in context.fact_groups.items():
        relevant = [fact.to_dict() for fact in facts
                    if not fact.source_refs or any(
                        selected_ids.intersection(ref.evidence_ids) for ref in fact.source_refs)]
        if relevant:
            groups[name] = relevant
    return {
        "batch": batch,
        "requirements": context.facts.get("draft_guidance", context.facts.get("guidance", {})),
        "context": {"project_key": context.project_key, "environment": context.environment,
                    "system_name": context.system_name,
                    "source_refs": [ref.to_dict() for ref in refs
                                    if not ref.evidence_ids or set(ref.evidence_ids) <= allowed],
                    "fact_groups": groups},
        "items": [item.to_dict() for item in selected],
    }


def _run_record(batch: str, state: str, run_id: str, **extra: Any) -> dict[str, Any]:
    return {"run_id": run_id, "batch": batch, "state": state,
            "recorded_at": datetime.now(timezone.utc).isoformat(), **extra}

def draft_scope_batch(context: ChangeScopeContext, proposal: ScopeProposal, batch: str,
                      model: Callable[[Mapping[str, Any]], Mapping[str, Any]],
                      *, allowed_evidence_ids: set[str] | None = None) -> ScopeProposal:
    """Ask a caller-provided model for one bounded JSON batch, never a DOCX.

    Run records live in document_fields so they survive serialisation without
    changing the ChangeScope contract or evidence status.
    """
    if not isinstance(batch, str) or not batch.strip():
        raise ValueError("draft batch is required")
    batch = batch.strip()
    batch_key = batch.casefold()
    allowed = ({eid for ref in context.source_refs for eid in ref.evidence_ids}
               if allowed_evidence_ids is None else set(allowed_evidence_ids))
    authoritative = {eid: ref for ref in context.source_refs for eid in ref.evidence_ids
                     if eid in allowed}
    run_id = str(uuid.uuid4())
    runs = proposal.document_fields.setdefault("draft_runs", [])
    if not isinstance(runs, list):
        runs = proposal.document_fields["draft_runs"] = []
    runs.append(_run_record(batch, "running", run_id))
    proposal.run_id = run_id
    proposal.transition(LifecycleState.DRAFTING)
    try:
        payload = model(_draft_input(context, proposal, batch, allowed))
        if not isinstance(payload, Mapping) or payload.get("batch") not in (None, batch):
            raise ValueError("malformed ChangeScope draft output")
        raw_items = payload.get("items")
        if not isinstance(raw_items, list):
            raise ValueError("structured ChangeScope draft output requires an items list")
        updates = []
        for raw in raw_items:
            if not isinstance(raw, Mapping) or "item_id" not in raw or "title" not in raw:
                raise ValueError("malformed ChangeScope draft item")
            item_id = str(raw["item_id"])
            if (item_id.casefold() != batch_key and
                    not item_id.casefold().startswith(batch_key + ".") and
                    (batch_key[-1:].isdigit() or not item_id.casefold().startswith(batch_key))):
                raise ValueError("draft output is outside the requested batch")
            item = ScopeItem(item_id=item_id, title=str(raw["title"]),
                             applicability=str(raw.get("applicability", "Decision required")),
                             reason=str(raw.get("reason", "")), sep_ids=tuple(raw.get("sep_ids", ())),
                             host_groups=tuple(raw.get("host_groups", ())), depends_on=tuple(raw.get("depends_on", ())),
                             option=raw.get("option"), task=tuple(raw.get("task", ())), why=tuple(raw.get("why", ())),
                             outcome=tuple(raw.get("outcome", ())), effort=str(raw.get("effort", "")),
                             operational_impact=str(raw.get("operational_impact", "")),
                             stakeholders=tuple(raw.get("stakeholders", ())),
                             source_refs=_refs(list(raw.get("source_refs", ())), allowed, authoritative),
                             decision_required=bool(raw.get("decision_required", True)))
            updates.append(item)
        update_ids = {item.item_id for item in updates}
        proposal.items = [old for old in proposal.items if old.item_id not in update_ids] + updates
        proposal.document_fields.update(dict(payload.get("document_fields", {})))
        proposal.transition(LifecycleState.DRAFT_READY)
        runs[-1].update(_run_record(batch, "succeeded", run_id, item_count=len(updates)))
    except BaseException as exc:
        if proposal.state == LifecycleState.DRAFTING:
            proposal.state = LifecycleState.FAILED
        runs[-1].update(_run_record(batch, "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed",
                                    run_id, error=str(exc)))
        raise
    return proposal

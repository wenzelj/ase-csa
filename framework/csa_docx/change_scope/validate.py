"""Deterministic validation for Change Scope proposals."""
from __future__ import annotations
import re
from pathlib import Path
from typing import Any
from .contract import ClaimRef, ScopeProposal, SourceRef
from .template_manifest import scan_output

_CREDENTIAL = re.compile(r"(?i)(password|secret|token)\s*[:=]")
_STANDARD_CATALOGUE = ("UR1.1", "UR1.2", "UR1.3", "UR3.1", "UR3.2", "UR3.3", "UR3.4", "UR3.5",
                       *[f"SR{i}" for i in range(1, 12)])


def _missing_value(value: Any) -> bool:
    while isinstance(value, dict) and "value" in value:
        value = value["value"]
    return value in (None, "", []) or (isinstance(value, str) and value.strip().casefold().startswith("tbc"))


def unresolved_value_classes(proposal: ScopeProposal, *, template_text: str = "") -> dict[str, list[dict[str, str]]]:
    """Classify unresolved values without making a project decision for them."""
    project_inputs: list[dict[str, str]] = []
    csa_not_established: list[dict[str, str]] = []
    template_guidance: list[dict[str, str]] = []

    for value in proposal.project_inputs:
        if _missing_value(value.value):
            project_inputs.append({"field": value.field_name, "code": "PROJECT_INPUT_UNRESOLVED",
                                   "message": f"Provide {value.field_name.replace('_', ' ')}."})

    for item in proposal.items:
        applicability = item.applicability.strip().casefold()
        if item.decision_required or applicability.startswith("decision required"):
            csa_not_established.append({"field": item.item_id, "code": "CSA_MAPPING_UNRESOLVED",
                                        "message": f"CSA catalogue mapping for {item.item_id} is not established."})
        elif not item.sep_ids:
            row = next((row for row in proposal.traceability
                        if isinstance(row, dict) and row.get("item_id") == item.item_id), {})
            if row.get("decision_required") or str(row.get("status", "")).casefold() == "unknown":
                csa_not_established.append({"field": item.item_id, "code": "CSA_MAPPING_UNRESOLVED",
                                            "message": f"CSA traceability for {item.item_id} is not established."})

    for row in proposal.traceability:
        if not isinstance(row, dict):
            continue
        item_id = str(row.get("item_id", ""))
        if item_id and (row.get("decision_required") or str(row.get("status", "")).casefold() == "unknown"):
            if not any(entry["field"] == item_id for entry in csa_not_established):
                csa_not_established.append({"field": item_id, "code": "CSA_MAPPING_UNRESOLVED",
                                            "message": f"CSA traceability for {item_id} is not established."})

    output = scan_output(template_text)
    for value in output["guidance"] + output["placeholders"]:
        template_guidance.append({"field": value, "code": "TEMPLATE_GUIDANCE_REMAINS",
                                  "message": "Template guidance requires review before issue."})
    return {"project_inputs": project_inputs, "csa_not_established": csa_not_established,
            "template_guidance": template_guidance}


def _supported_ref(ref: Any) -> bool:
    status = (ref.status or "").casefold()
    kind = ref.kind.casefold().replace("_", "-")
    return status == "verified" or (kind == "project-input" and status in {"provided", "verified"})


def _claim_refs(proposal: ScopeProposal) -> list[tuple[str, ClaimRef]]:
    claims = [(f"proposal:{claim.claim_id}", claim) for claim in proposal.claims]
    for item in proposal.items:
        claims.extend((f"{item.item_id}:{claim.claim_id}", claim) for claim in item.claims)
    return claims


def _claim_findings(proposal: ScopeProposal, *, current_source_hash: str | None) -> dict[str, list[dict[str, str]]]:
    findings = {name: [] for name in ("unsupported", "stale", "missing", "inconsistent")}
    seen: set[str] = set()
    for location, claim in _claim_refs(proposal):
        if claim.claim_id in seen:
            findings["inconsistent"].append({"code": "DUPLICATE_CLAIM_ID", "message": claim.claim_id})
        seen.add(claim.claim_id)
        if not claim.factual:
            continue
        if not claim.source_refs:
            findings["missing"].append({"code": "CLAIM_MISSING_SOURCE", "message": location})
            continue
        for ref in claim.source_refs:
            kind = ref.kind.casefold().replace("_", "-")
            status = (ref.status or "").casefold()
            if not ref.source or (not ref.evidence_ids and not ref.anchor and kind != "project-input"):
                findings["missing"].append({"code": "CLAIM_MISSING_REFERENCE", "message": location})
            if kind == "project-input":
                if "project" not in ref.label.casefold() or status not in {"provided", "verified"}:
                    findings["inconsistent"].append({"code": "PROJECT_INPUT_NOT_LABELLED", "message": location})
            elif status != "verified":
                findings["unsupported"].append({"code": "CLAIM_UNSUPPORTED_EVIDENCE", "message": location})
            source = str(ref.source)
            if source and not re.match(r"^[a-z][a-z0-9+.-]*://", source, re.I) and not Path(source).is_file():
                findings["missing"].append({"code": "CLAIM_SOURCE_MISSING", "message": f"{location}: {source}"})
            if ref.source_hash and current_source_hash and ref.source_hash != current_source_hash:
                findings["stale"].append({"code": "CLAIM_SOURCE_STALE", "message": location})
    return findings


def _addresses(proposal: ScopeProposal) -> dict[str, tuple[str, ...]]:
    result: dict[str, tuple[str, ...]] = {}
    for row in proposal.traceability:
        if not isinstance(row, dict) or not row.get("item_id"):
            continue
        values = row.get("addresses", row.get("sep_ids", ()))
        result[str(row["item_id"])] = tuple(str(value) for value in (values or ()))
    return result


def validate_open_items(proposal: ScopeProposal, *, template_text: str = "") -> dict[str, Any]:
    """Ensure each unresolved decision has an owned open question."""
    errors: list[dict[str, str]] = []
    active = [item for item in proposal.open_items if item.status.casefold() != "closed"]
    questions = [" ".join(item.question.casefold().split()) for item in active]
    exceptions = proposal.document_fields.get("approved_exceptions", ())
    exceptions = {str(value).casefold() for value in (exceptions or ())}

    def covered(needle: str, item_id: str = "") -> bool:
        needle = needle.casefold()
        return any(needle in question and (not item_id or item_id.casefold() in question)
                   for question in questions)

    def require(needle: str, item_id: str = "") -> None:
        if needle.casefold() not in exceptions and not covered(needle, item_id):
            errors.append({"code": "MISSING_OPEN_ITEM", "message": item_id or needle})

    for item in proposal.items:
        if item.decision_required or item.applicability.casefold().startswith("decision required"):
            require("catalogue applicability", item.item_id)
        for dependency in item.depends_on:
            # The draft lane cannot prove dependencies from the proposal alone;
            # an open question is required whenever the item carries one.
            require(f"dependency {dependency}", item.item_id)
        if not item.effort:
            require("delivery effort", item.item_id)
        if not any(token in item.operational_impact.casefold() for token in ("outage", "downtime", "none")):
            require("outage or downtime", item.item_id)
    for value in proposal.project_inputs:
        if value.required_for_build and value.decision_status.casefold() not in {"provided", "closed"}:
            require(f"project input {value.field_name}")
    for placeholder in scan_output(template_text)["placeholders"]:
        require(f"template placeholder {placeholder}")

    for item in proposal.open_items:
        if item.status.casefold() != "closed" and not item.owner.strip():
            errors.append({"code": "OPEN_ITEM_MISSING_OWNER", "message": item.question})
    return {"status": "READY" if not errors else "BLOCKED", "errors": errors,
            "open_items": len(proposal.open_items), "active_open_items": len(active)}

def validate_proposal(proposal: ScopeProposal, *, current_source_hash: str | None = None,
                      current_template_hash: str | None = None, template_text: str = "") -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    decisions: list[dict[str, str]] = []
    claim_findings = _claim_findings(proposal, current_source_hash=current_source_hash)
    for category, entries in claim_findings.items():
        errors.extend(entries)
    if proposal.environment not in {"UAT", "PRD"}:
        errors.append({"code": "ENVIRONMENT_INVALID", "message": "environment must be UAT or PRD"})
    if current_source_hash and proposal.source_hash != current_source_hash:
        errors.append({"code": "STALE_SOURCE", "message": "source hash changed; prepare again"})
    if current_template_hash and proposal.template_hash != current_template_hash:
        errors.append({"code": "STALE_TEMPLATE", "message": "template hash changed; prepare again"})
    ids = [item.item_id for item in proposal.items]
    for item_id in _STANDARD_CATALOGUE:
        count = ids.count(item_id)
        if count == 0:
            errors.append({"code": "MISSING_CATALOGUE_ITEM", "message": item_id})
        elif count > 1:
            errors.append({"code": "DUPLICATE_CATALOGUE_ITEM", "message": item_id})
    if len({host.group_id for host in proposal.host_groups}) != len(proposal.host_groups):
        errors.append({"code": "DUPLICATE_HOST_GROUP", "message": "host group IDs must be unique"})
    groups = {host.group_id for host in proposal.host_groups}
    for item in proposal.items:
        if item.applicability.lower().startswith("applies"):
            if not item.host_groups: errors.append({"code": "MISSING_HOST_GROUPS", "message": item.item_id})
            if any(group not in groups for group in item.host_groups):
                errors.append({"code": "UNKNOWN_HOST_GROUP", "message": item.item_id})
            if not item.source_refs or not any(_supported_ref(ref) for ref in item.source_refs):
                errors.append({"code": "MISSING_EVIDENCE", "message": item.item_id})
            if not item.stakeholders or not item.operational_impact:
                errors.append({"code": "MISSING_IMPACT_OR_STAKEHOLDERS", "message": item.item_id})
        elif item.applicability.casefold().startswith("n/a"):
            if not item.reason.strip() and (":" not in item.applicability or
                                            not item.applicability.split(":", 1)[1].strip()):
                errors.append({"code": "MISSING_NA_REASON", "message": item.item_id})
        elif not item.applicability.casefold().startswith("decision required"):
            errors.append({"code": "INVALID_APPLICABILITY", "message": item.item_id})
        if item.decision_required:
            decisions.append({"code": "DECISION_REQUIRED", "message": item.item_id})
        for ref in item.source_refs:
            if ref.status and ref.status.casefold() in {"unsupported", "unverified"}:
                errors.append({"code": "UNSUPPORTED_EVIDENCE", "message": f"{item.item_id}: {ref.label}"})
        if item.item_id.startswith("SR") and item.item_id[2:].isdigit() and int(item.item_id[2:]) >= 12:
            if not item.depends_on or not item.source_refs or not all(
                    (ref.status or "").casefold() == "verified" for ref in item.source_refs):
                errors.append({"code": "UNVERIFIED_SYSTEM_DEPENDENCY", "message": item.item_id})
    addresses = _addresses(proposal)
    for item in proposal.items:
        if item.item_id in addresses and tuple(item.sep_ids) != addresses[item.item_id]:
            errors.append({"code": "TRACEABILITY_MISMATCH", "message": item.item_id})
    if _CREDENTIAL.search(template_text):
        errors.append({"code": "CREDENTIAL_TEXT", "message": "credential-like text is not permitted"})
    open_item_result = validate_open_items(proposal, template_text=template_text)
    errors.extend(open_item_result["errors"])
    unresolved = unresolved_value_classes(proposal, template_text=template_text)
    for entry in unresolved["csa_not_established"]:
        errors.append(entry)
    output = scan_output(template_text)
    if output["guidance"]: errors.append({"code": "GUIDANCE_REMAINS", "message": "template guidance remains"})
    if output["placeholders"]: errors.append({"code": "PLACEHOLDER_REMAINS", "message": ", ".join(output["placeholders"][:5])})
    claim_count = len(_claim_refs(proposal))
    supported_claims = claim_count - sum(len(entries) for entries in claim_findings.values())
    result = {"status": "BLOCKED" if errors else "READY", "errors": errors, "warnings": warnings,
              "decision_required": decisions, "claim_findings": claim_findings,
              "open_items": open_item_result,
              "unresolved": unresolved,
              "claim_coverage": {"claims": claim_count, "supported": max(0, supported_claims),
                                 "coverage": (supported_claims / claim_count if claim_count else 1.0)}}
    proposal.validation = result
    return result

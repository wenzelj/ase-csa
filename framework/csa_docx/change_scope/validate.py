"""Deterministic validation for Change Scope proposals."""
from __future__ import annotations
import re
from typing import Any
from .contract import ScopeProposal
from .template_manifest import scan_output

_CREDENTIAL = re.compile(r"(?i)(password|secret|token)\s*[:=]")
_STANDARD_CATALOGUE = ("UR1.1", "UR1.2", "UR1.3", "UR3.1", "UR3.2", "UR3.3", "UR3.4", "UR3.5",
                       *[f"SR{i}" for i in range(1, 12)])


def _supported_ref(ref: Any) -> bool:
    status = (ref.status or "").casefold()
    kind = ref.kind.casefold().replace("_", "-")
    return status == "verified" or (kind == "project-input" and status in {"provided", "verified"})


def _addresses(proposal: ScopeProposal) -> dict[str, tuple[str, ...]]:
    result: dict[str, tuple[str, ...]] = {}
    for row in proposal.traceability:
        if not isinstance(row, dict) or not row.get("item_id"):
            continue
        values = row.get("addresses", row.get("sep_ids", ()))
        result[str(row["item_id"])] = tuple(str(value) for value in (values or ()))
    return result

def validate_proposal(proposal: ScopeProposal, *, current_source_hash: str | None = None,
                      current_template_hash: str | None = None, template_text: str = "") -> dict[str, Any]:
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    decisions: list[dict[str, str]] = []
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
    output = scan_output(template_text)
    if output["guidance"]: errors.append({"code": "GUIDANCE_REMAINS", "message": "template guidance remains"})
    if output["placeholders"]: errors.append({"code": "PLACEHOLDER_REMAINS", "message": ", ".join(output["placeholders"][:5])})
    result = {"status": "BLOCKED" if errors else "READY", "errors": errors, "warnings": warnings,
              "decision_required": decisions}
    proposal.validation = result
    return result

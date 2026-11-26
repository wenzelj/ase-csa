"""Deterministic validation for Change Scope proposals."""
from __future__ import annotations
import re
from typing import Any
from .contract import ScopeProposal
from .template_manifest import scan_output

_CREDENTIAL = re.compile(r"(?i)(password|secret|token)\s*[:=]")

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
    required_catalogue = ("UR1.1", "UR1.2", "UR1.3", "UR3.1", "UR3.2", "UR3.3", "UR3.4", "UR3.5",
                          *[f"SR{i}" for i in range(1, 12)])
    for item_id in required_catalogue:
        if item_id not in ids:
            errors.append({"code": "MISSING_CATALOGUE_ITEM", "message": item_id})
    if len({host.group_id for host in proposal.host_groups}) != len(proposal.host_groups):
        errors.append({"code": "DUPLICATE_HOST_GROUP", "message": "host group IDs must be unique"})
    groups = {host.group_id for host in proposal.host_groups}
    for item in proposal.items:
        if item.applicability.lower().startswith("applies"):
            if not item.host_groups: errors.append({"code": "MISSING_HOST_GROUPS", "message": item.item_id})
            if any(group not in groups for group in item.host_groups):
                errors.append({"code": "UNKNOWN_HOST_GROUP", "message": item.item_id})
            if not item.source_refs:
                errors.append({"code": "MISSING_EVIDENCE", "message": item.item_id})
            if not item.stakeholders or not item.operational_impact:
                errors.append({"code": "MISSING_IMPACT_OR_STAKEHOLDERS", "message": item.item_id})
        if item.decision_required:
            decisions.append({"code": "DECISION_REQUIRED", "message": item.item_id})
        for ref in item.source_refs:
            if ref.status and ref.status.casefold() in {"unsupported", "unverified"}:
                errors.append({"code": "UNSUPPORTED_EVIDENCE", "message": f"{item.item_id}: {ref.label}"})
    if _CREDENTIAL.search(template_text):
        errors.append({"code": "CREDENTIAL_TEXT", "message": "credential-like text is not permitted"})
    output = scan_output(template_text)
    if output["guidance"]: errors.append({"code": "GUIDANCE_REMAINS", "message": "template guidance remains"})
    if output["placeholders"]: errors.append({"code": "PLACEHOLDER_REMAINS", "message": ", ".join(output["placeholders"][:5])})
    result = {"status": "BLOCKED" if errors else "READY", "errors": errors, "warnings": warnings,
              "decision_required": decisions}
    proposal.validation = result
    return result

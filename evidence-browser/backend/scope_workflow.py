"""Evidence Browser adapter for the framework ChangeScope package."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

FRAMEWORK = Path(__file__).resolve().parents[2] / "framework"
if str(FRAMEWORK) not in sys.path:
    sys.path.insert(0, str(FRAMEWORK))

from csa_docx.change_scope.prepare import prepare_scope
from csa_docx.change_scope.contract import LifecycleState, ScopeProposal, _clean
from csa_docx.change_scope.validate import validate_proposal, unresolved_value_classes
from csa_docx.change_scope.writer import build_scope_docx
from csa_docx.change_scope.preview import preview_scope_docx

TEMPLATE = Path(__file__).resolve().parents[3] / "CSA Template" / "NetSeg Change Scope Options - TEMPLATE - v0.1.docx"

_PROJECT_INPUT_ALIASES = {
    "document_owner": ("document_owner",),
    # Keep the canonical names aligned with the framework's required fields;
    # accept the Browser's historical plural aliases on input.
    "document_reviewer": ("document_reviewer", "document_reviewers", "reviewers"),
    "document_approver": ("document_approver", "document_approvers", "approvers"),
    "document_register": ("document_register", "document_register_values"),
    "programme": ("programme", "programme_wording"),
    "catalogue_decisions": ("catalogue_decisions", "catalogue_applicability"),
    "acceptance": ("acceptance",),
}
_REQUIRED_PROJECT_INPUTS = frozenset(_PROJECT_INPUT_ALIASES) - {"acceptance"}

def _unwrap_input_value(value: Any) -> Any:
    """Return the stored scalar/list value from legacy Browser wrappers."""
    current = value
    while isinstance(current, dict) and "value" in current:
        current = current["value"]
    return current


def _project_inputs(payload: dict[str, Any], facts: dict[str, Any]) -> list[dict[str, Any]] | None:
    supplied = payload.get("project_inputs")
    if supplied is not None:
        return supplied
    values: list[dict[str, Any]] = []
    for name, aliases in _PROJECT_INPUT_ALIASES.items():
        for alias in aliases:
            if alias in facts:
                value = facts.pop(alias)
                values.append({"field_name": name, "value": value,
                               "provenance": "project-input",
                               "required_for_build": name in _REQUIRED_PROJECT_INPUTS})
                break
    return values or None


def _proposal_diagnostics(proposal: ScopeProposal) -> dict[str, Any]:
    field_provenance: dict[str, dict[str, Any]] = {}
    missing_inputs: list[dict[str, Any]] = []
    input_names = {item.field_name for item in proposal.project_inputs}
    for item in proposal.project_inputs:
        status = item.decision_status.casefold()
        value = _unwrap_input_value(item.value)
        value_missing = value in (None, "", []) or (
            isinstance(value, str) and value.strip().casefold().startswith("tbc"))
        # The value is authoritative for Browser-entered controls. Older
        # proposal packages may carry a stale decision_status after a user
        # supplied a real value, so do not report a populated value as missing.
        missing = item.required_for_build and value_missing
        field_provenance[item.field_name] = {
            "source": "project-input",
            "provenance": _clean(item.provenance),
            "value": _clean(value),
            "status": "missing" if missing else status,
            "required_for_build": item.required_for_build,
        }
        if missing:
            missing_inputs.append({"field": item.field_name, "code": "MISSING_PROJECT_INPUT",
                                   "message": f"Provide {item.field_name.replace('_', ' ')}.",
                                   "required_for_build": True})
    for name, value in proposal.document_fields.items():
        if name.startswith("__") or name in input_names:
            continue
        source = "framework-derived" if name in {"system_name", "environment", "source_hash", "template_hash"} else "csa-derived"
        field_provenance.setdefault(name, {"source": source, "value": _clean(value), "status": "provided"})
    unresolved = unresolved_value_classes(proposal)
    # Validation may have inspected the actual template text; retain that
    # class when rebuilding the Browser view from the persisted proposal.
    persisted = proposal.validation.get("unresolved", {}) if proposal.validation else {}
    if persisted.get("template_guidance"):
        unresolved["template_guidance"] = persisted["template_guidance"]
    # Keep the older missing_inputs projection for Browser compatibility while
    # exposing the three distinct sources of unresolved document content.
    return {"field_provenance": field_provenance, "missing_inputs": missing_inputs,
            "unresolved": unresolved,
            "unresolved_project_inputs": unresolved["project_inputs"],
            "csa_not_established": unresolved["csa_not_established"],
            "template_guidance": unresolved["template_guidance"]}


def _proposal_view(proposal: ScopeProposal) -> dict[str, Any]:
    view = proposal.to_dict()
    for item in view.get("project_inputs", []):
        if isinstance(item, dict) and "value" in item:
            item["value"] = _unwrap_input_value(item["value"])
    fields = view.get("document_fields")
    if isinstance(fields, dict):
        for name in _PROJECT_INPUT_ALIASES:
            if name in fields:
                fields[name] = _unwrap_input_value(fields[name])
    diagnostics = _proposal_diagnostics(proposal)
    view.update(diagnostics)
    validation = proposal.validation or {}
    view["readiness"] = {"state": proposal.state.value,
                          "status": "validation-blocked" if validation.get("status") == "BLOCKED"
                          else "csa-mappings-unresolved" if diagnostics["csa_not_established"]
                          else "template-guidance-unresolved" if diagnostics["template_guidance"]
                          else "missing-inputs" if diagnostics["missing_inputs"] else proposal.state.value,
                          "missing_inputs": diagnostics["missing_inputs"],
                          "unresolved": diagnostics["unresolved"],
                          "validation_errors": validation.get("errors", [])}
    return view

def _root(project: dict[str, str]) -> Path:
    return Path(project["work_dir"]).expanduser() / "scope-proposals"

def _proposal_dir(project: dict[str, str], proposal_id: str) -> Path:
    return _root(project) / proposal_id

def snapshot(project: dict[str, str], environment: str | None = None) -> dict[str, Any]:
    root = _root(project)
    proposals = []
    if root.is_dir():
        for path in sorted(root.glob("*/proposal.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                try:
                    view = _proposal_view(ScopeProposal.from_dict(raw))
                    # proposal_id is package metadata rather than a ScopeProposal
                    # field; retain it so the Browser can address build/validate.
                    if raw.get("proposal_id"):
                        view["proposal_id"] = raw["proposal_id"]
                    proposals.append(view)
                except (KeyError, TypeError, ValueError):
                    # Keep the snapshot tolerant of older lightweight packages.
                    proposals.append(raw)
            except (OSError, ValueError): continue
    matching = [item for item in proposals if not environment or item.get("environment") == environment]
    return {"project_key": project["key"], "template": str(TEMPLATE), "proposals": proposals,
            "latest": matching[-1] if matching else None, "generated_at": datetime.now(timezone.utc).isoformat()}

def prepare(project: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
    environment = payload.get("environment")
    facts = dict(payload.get("facts") or {})
    project_inputs = _project_inputs(payload, facts)
    proposal, result = prepare_scope(project=project, environment=environment,
                                     template_path=payload.get("template") or TEMPLATE,
                                     source_document=payload.get("source_document"),
                                     facts=facts, project_inputs=project_inputs)
    if proposal is None: return result
    for item in proposal.project_inputs:
        if item.field_name in proposal.document_fields or item.field_name in _PROJECT_INPUT_ALIASES:
            proposal.document_fields[item.field_name] = item.value
            if item.field_name == "document_reviewer":
                proposal.document_fields["reviewers"] = item.value
                proposal.document_fields["document_reviewers"] = item.value
            elif item.field_name == "document_approver":
                proposal.document_fields["approvers"] = item.value
                proposal.document_fields["document_approvers"] = item.value
            elif item.field_name == "document_reviewers":
                proposal.document_fields["reviewers"] = item.value
            elif item.field_name == "document_approvers":
                proposal.document_fields["approvers"] = item.value
    diagnostics = _proposal_diagnostics(proposal)
    proposal_id = payload.get("proposal_id") or f"{project['key']}-{environment.lower()}"
    target = _proposal_dir(project, proposal_id); target.mkdir(parents=True, exist_ok=True)
    (target / "manifest.json").write_text(json.dumps({"proposal_id": proposal_id, "context": result.get("context"),
                                                        "manifest": result.get("manifest")}, indent=2), encoding="utf-8")
    package = _proposal_view(proposal)
    package["proposal_id"] = proposal_id
    (target / "proposal.json").write_text(json.dumps(package, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    result["proposal_id"] = proposal_id
    result["proposal"] = _proposal_view(proposal)
    result.update(diagnostics)
    return result

def validate(project: dict[str, str], proposal_id: str) -> dict[str, Any]:
    path = _proposal_dir(project, proposal_id) / "proposal.json"
    if not path.is_file(): return {"status": "NOT_FOUND", "proposal_id": proposal_id}
    proposal = ScopeProposal.from_dict(json.loads(path.read_text(encoding="utf-8")))
    result = validate_proposal(proposal)
    path.write_text(proposal.to_json(), encoding="utf-8")
    (_proposal_dir(project, proposal_id) / "validation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return {"proposal_id": proposal_id, **result, **_proposal_diagnostics(proposal),
            "proposal": _proposal_view(proposal)}


def submit_draft(project: dict[str, str], proposal_id: str, batch: str, *,
                 manager: Any = None) -> dict[str, Any]:
    """Queue one bounded ChangeScope batch through the Browser job manager."""
    path = _proposal_dir(project, proposal_id) / "proposal.json"
    if not path.is_file():
        return {"status": "NOT_FOUND", "proposal_id": proposal_id}
    proposal = ScopeProposal.from_dict(json.loads(path.read_text(encoding="utf-8")))
    if proposal.state not in {LifecycleState.READY_TO_DRAFT, LifecycleState.DRAFT_READY,
                              LifecycleState.FAILED}:
        return {"status": "BLOCKED", "proposal_id": proposal_id,
                "message": f"proposal is not ready to draft: {proposal.state.value}"}
    if not isinstance(batch, str) or not batch.strip():
        return {"status": "BLOCKED", "proposal_id": proposal_id,
                "message": "draft batch is required"}
    if manager is None:
        from .jobs import JobManager
        from .app import agents_dir
        manager = JobManager(agents_dir())
    from .models import CommandRequest
    job = manager.submit(project, "scope_draft",
                         CommandRequest(target=batch, options={"proposal": proposal_id}))
    row = job.model_dump() if hasattr(job, "model_dump") else dict(job)
    folder = _proposal_dir(project, proposal_id) / "draft-jobs" / str(row["id"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "request.json").write_text(json.dumps(
        {"proposal_id": proposal_id, "batch": batch, "job_id": row["id"]},
        indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"status": "QUEUED", "proposal_id": proposal_id, "batch": batch, "job": row}


def draft(project: dict[str, str], proposal_id: str, batch: str, *,
          manager: Any = None) -> dict[str, Any]:
    """Compatibility name for the Browser ChangeScope draft action."""
    return submit_draft(project, proposal_id, batch, manager=manager)


def draft_outcome(project: dict[str, str], proposal_id: str, job: Any,
                  *, manager: Any = None) -> dict[str, Any]:
    """Expose terminal job state without converting it into a DOCX operation."""
    row = job.model_dump() if hasattr(job, "model_dump") else dict(job)
    state = str(row.get("state", "")).lower()
    status = {"queued": "QUEUED", "running": "RUNNING", "succeeded": "DRAFTED",
              "failed": "FAILED", "interrupted": "INTERRUPTED",
              "cancelled": "CANCELLED"}.get(state, "UNKNOWN")
    return {"status": status, "proposal_id": proposal_id, "job": row}

def build(project: dict[str, str], proposal_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("confirmed") is not True:
        return {"status": "BLOCKED", "message": "explicit build confirmation is required"}
    path = _proposal_dir(project, proposal_id) / "proposal.json"
    if not path.is_file(): return {"status": "NOT_FOUND", "proposal_id": proposal_id}
    proposal = ScopeProposal.from_dict(json.loads(path.read_text(encoding="utf-8")))
    diagnostics = _proposal_diagnostics(proposal)
    if diagnostics["missing_inputs"]:
        return {"status": "BLOCKED", "proposal_id": proposal_id, "message": "required project inputs are missing",
                **diagnostics}
    if proposal.state not in {LifecycleState.DRAFT_READY, LifecycleState.READY_TO_BUILD}:
        return {"status": "BLOCKED", "proposal_id": proposal_id,
                "message": f"proposal is not ready to build: {proposal.state.value}", **diagnostics}
    if diagnostics["csa_not_established"]:
        return {"status": "BLOCKED", "proposal_id": proposal_id,
                "message": "required CSA-derived mappings are unresolved",
                **diagnostics}
    validation = validate_proposal(proposal)
    if validation.get("status") != "READY":
        proposal.state = LifecycleState.VALIDATION_BLOCKED
        proposal.validation = validation
        path.write_text(proposal.to_json(), encoding="utf-8")
        return {"status": "BLOCKED", "proposal_id": proposal_id,
                "message": "proposal validation is blocking build", "validation": validation, **diagnostics}
    proposal.state = LifecycleState.READY_TO_BUILD
    default_name = f"NetSeg_Change_Scope_{proposal.system_name.replace(' ', '')}_{proposal.environment}_v0.1.docx"
    output = Path(payload.get("output") or (Path(project["project_root"]).expanduser() / "03 Scope Proposal" / "01 Final Version" / default_name))
    try:
        result = build_scope_docx(proposal, payload.get("template") or TEMPLATE, output,
                                  confirm_overwrite=bool(payload.get("overwrite")), issued=True)
    except (OSError, ValueError, FileExistsError) as exc:
        return {"status": "BLOCKED", "proposal_id": proposal_id, "message": str(exc)}
    path.write_text(proposal.to_json(), encoding="utf-8")
    return {"status": "BUILT", "proposal_id": proposal_id, "output": str(result), "output_hash": proposal.output_hash,
            **_proposal_diagnostics(proposal)}

def discard(project: dict[str, str], proposal_id: str) -> dict[str, Any]:
    target = _proposal_dir(project, proposal_id)
    if not target.is_dir(): return {"status": "NOT_FOUND", "proposal_id": proposal_id}
    archive = _root(project) / "archive" / proposal_id
    archive.parent.mkdir(parents=True, exist_ok=True)
    target.rename(archive)
    return {"status": "DISCARDED", "proposal_id": proposal_id, "archive": str(archive)}

def preview(project: dict[str, str], proposal_id: str) -> dict[str, Any]:
    output = _proposal_dir(project, proposal_id) / "output"
    files = sorted(output.glob("*.docx")) if output.is_dir() else []
    return preview_scope_docx(files[-1]) if files else {"status": "NOT_FOUND", "proposal_id": proposal_id}

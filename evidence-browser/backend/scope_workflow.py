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
from csa_docx.change_scope.contract import LifecycleState, ScopeProposal
from csa_docx.change_scope.validate import validate_proposal
from csa_docx.change_scope.writer import build_scope_docx
from csa_docx.change_scope.preview import preview_scope_docx

TEMPLATE = Path(__file__).resolve().parents[3] / "CSA Template" / "NetSeg Change Scope Options - TEMPLATE - v0.1.docx"

def _root(project: dict[str, str]) -> Path:
    return Path(project["work_dir"]).expanduser() / "scope-proposals"

def _proposal_dir(project: dict[str, str], proposal_id: str) -> Path:
    return _root(project) / proposal_id

def snapshot(project: dict[str, str], environment: str | None = None) -> dict[str, Any]:
    root = _root(project)
    proposals = []
    if root.is_dir():
        for path in sorted(root.glob("*/proposal.json")):
            try: proposals.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError): continue
    matching = [item for item in proposals if not environment or item.get("environment") == environment]
    return {"project_key": project["key"], "template": str(TEMPLATE), "proposals": proposals,
            "latest": matching[-1] if matching else None, "generated_at": datetime.now(timezone.utc).isoformat()}

def prepare(project: dict[str, str], payload: dict[str, Any]) -> dict[str, Any]:
    environment = payload.get("environment")
    proposal, result = prepare_scope(project=project, environment=environment,
                                     template_path=payload.get("template") or TEMPLATE,
                                     source_document=payload.get("source_document"),
                                     facts=payload.get("facts") or {})
    if proposal is None: return result
    proposal_id = payload.get("proposal_id") or f"{project['key']}-{environment.lower()}"
    target = _proposal_dir(project, proposal_id); target.mkdir(parents=True, exist_ok=True)
    (target / "manifest.json").write_text(json.dumps({"proposal_id": proposal_id, "context": result.get("context"),
                                                        "manifest": result.get("manifest")}, indent=2), encoding="utf-8")
    (target / "proposal.json").write_text(proposal.to_json(), encoding="utf-8")
    result["proposal_id"] = proposal_id
    return result

def validate(project: dict[str, str], proposal_id: str) -> dict[str, Any]:
    path = _proposal_dir(project, proposal_id) / "proposal.json"
    if not path.is_file(): return {"status": "NOT_FOUND", "proposal_id": proposal_id}
    proposal = ScopeProposal.from_dict(json.loads(path.read_text(encoding="utf-8")))
    result = validate_proposal(proposal)
    path.write_text(proposal.to_json(), encoding="utf-8")
    (_proposal_dir(project, proposal_id) / "validation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return {"proposal_id": proposal_id, **result, "proposal": proposal.to_dict()}

def build(project: dict[str, str], proposal_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("confirmed") is not True:
        return {"status": "BLOCKED", "message": "explicit build confirmation is required"}
    path = _proposal_dir(project, proposal_id) / "proposal.json"
    if not path.is_file(): return {"status": "NOT_FOUND", "proposal_id": proposal_id}
    proposal = ScopeProposal.from_dict(json.loads(path.read_text(encoding="utf-8")))
    proposal.state = LifecycleState.READY_TO_BUILD
    default_name = f"NetSeg_Change_Scope_{proposal.system_name.replace(' ', '')}_{proposal.environment}_v0.1.docx"
    output = Path(payload.get("output") or (Path(project["project_root"]).expanduser() / "03 Scope Proposal" / "01 Final Version" / default_name))
    try:
        result = build_scope_docx(proposal, payload.get("template") or TEMPLATE, output, confirm_overwrite=bool(payload.get("overwrite")))
    except (OSError, ValueError, FileExistsError) as exc:
        return {"status": "BLOCKED", "proposal_id": proposal_id, "message": str(exc)}
    path.write_text(proposal.to_json(), encoding="utf-8")
    return {"status": "BUILT", "proposal_id": proposal_id, "output": str(result), "output_hash": proposal.output_hash}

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

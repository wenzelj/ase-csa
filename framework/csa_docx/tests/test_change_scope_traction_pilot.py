import hashlib
import json
import shutil
from pathlib import Path

from csa_docx.change_scope.prepare import prepare_scope
from csa_docx.change_scope.validate import validate_proposal

ROOT = Path(__file__).resolve().parents[4]
PROJECT_ROOT = ROOT / "Traction Scada"
TEMPLATE = ROOT / "CSA Template/NetSeg Change Scope Options - TEMPLATE - v0.1.docx"
SOURCE = PROJECT_ROOT / "02 Current State Assessment/01 Final Version/NT_NetSeg_Current_State_Assessment_TractionPowerSCADA_v0.1.docx"

def test_traction_prepare_is_traceable_and_build_ready(tmp_path):
    before_source = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    before_template = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
    shutil.copy2(PROJECT_ROOT / "csa-work-v2/csa.sqlite", tmp_path / "csa.sqlite")
    project = {"key": "traction-scada", "application": "Traction Scada", "project_root": str(PROJECT_ROOT),
               "work_dir": str(tmp_path), "working_docx": str(SOURCE)}
    proposal, result = prepare_scope(project=project, environment="UAT", template_path=TEMPLATE)
    assert proposal is not None and result["status"] == "READY"
    assert len(proposal.host_groups) == 18
    assert proposal.source_hash.startswith("sha256:") and proposal.template_hash.startswith("sha256:")
    validation = validate_proposal(proposal)
    assert validation["status"] == "READY"
    assert {item.item_id for item in proposal.items} >= {
        "UR1.1", "UR1.2", "UR1.3", "UR3.1", "UR3.2", "UR3.3", "UR3.4", "UR3.5",
        *[f"SR{i}" for i in range(1, 12)],
    }
    assert hashlib.sha256(SOURCE.read_bytes()).hexdigest() == before_source
    assert hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() == before_template
    assert not list(tmp_path.glob("*.docx")), "prepare must not create a DOCX"

def test_traction_missing_environment_blocks(tmp_path):
    project = {"key": "traction-scada", "application": "Traction Scada", "project_root": str(PROJECT_ROOT),
               "work_dir": str(tmp_path), "working_docx": str(SOURCE)}
    proposal, result = prepare_scope(project=project, environment=None, template_path=TEMPLATE)
    assert proposal is None and result["status"] == "BLOCKED"

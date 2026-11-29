import json
from pathlib import Path
from backend import scope_workflow

def test_scope_snapshot_is_empty_without_package(tmp_path):
    project = {"key": "demo", "work_dir": str(tmp_path)}
    result = scope_workflow.snapshot(project)
    assert result["project_key"] == "demo"
    assert result["proposals"] == []

def test_scope_prepare_requires_environment(tmp_path):
    project = {"key": "demo", "application": "Demo", "project_root": str(tmp_path), "work_dir": str(tmp_path)}
    result = scope_workflow.prepare(project, {})
    assert result["status"] == "BLOCKED"

def test_scope_snapshot_filters_environment(tmp_path):
    root = tmp_path / "scope-proposals" / "p"; root.mkdir(parents=True)
    (root / "proposal.json").write_text(json.dumps({"proposal_id": "demo-prd", "project_key": "demo", "environment": "PRD", "state": "ready-to-draft"}))
    project = {"key": "demo", "work_dir": str(tmp_path)}
    assert scope_workflow.snapshot(project, "UAT")["latest"] is None
    latest = scope_workflow.snapshot(project, "PRD")["latest"]
    assert latest["environment"] == "PRD"
    assert latest["proposal_id"] == "demo-prd"

def test_project_inputs_are_framework_records_not_nested_values():
    facts = {
        "document_owner": "Orro",
        "reviewers": ["TBC — project input required"],
        "approvers": ["TBC — project input required"],
        "document_register": "Change Scope Options – Traction Scada",
        "programme": "OT 3.5 Migration Program",
        "catalogue_applicability": "Decision required",
        "acceptance": "Not recorded",
    }
    records = scope_workflow._project_inputs({}, facts)
    assert records is not None
    assert {record["field_name"] for record in records} == {
        "document_owner", "document_reviewer", "document_approver",
        "document_register", "programme", "catalogue_decisions", "acceptance",
    }
    owner = next(record for record in records if record["field_name"] == "document_owner")
    assert owner["value"] == "Orro"
    assert not isinstance(owner["value"], dict)

def test_proposal_view_unwraps_legacy_project_input_values():
    from csa_docx.change_scope.contract import ProjectInput, ScopeProposal
    proposal = ScopeProposal(project_key="demo", environment="UAT", system_name="Demo",
                             source_hash="source", template_hash="template",
                             project_inputs=[ProjectInput("document_owner", {"value": "Orro"},
                                                          "project-input", True, "provided")],
                             document_fields={"document_owner": {"value": "Orro"}})
    view = scope_workflow._proposal_view(proposal)
    assert view["project_inputs"][0]["value"] == "Orro"
    assert view["document_fields"]["document_owner"] == "Orro"


def test_populated_owner_is_not_missing_when_decision_status_is_stale():
    from csa_docx.change_scope.contract import ProjectInput, ScopeProposal
    proposal = ScopeProposal(project_key="demo", environment="UAT", system_name="Demo",
                             source_hash="source", template_hash="template",
                             project_inputs=[ProjectInput("document_owner", "Orro",
                                                          "project-input", True, "decision-required")])
    assert scope_workflow._proposal_diagnostics(proposal)["missing_inputs"] == []

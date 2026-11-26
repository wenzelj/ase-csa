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
    (root / "proposal.json").write_text(json.dumps({"project_key": "demo", "environment": "PRD", "state": "ready-to-draft"}))
    project = {"key": "demo", "work_dir": str(tmp_path)}
    assert scope_workflow.snapshot(project, "UAT")["latest"] is None
    assert scope_workflow.snapshot(project, "PRD")["latest"]["environment"] == "PRD"

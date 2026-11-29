from pathlib import Path

from csa_docx.change_scope.prepare import prepare_scope, prefill


ROOT = Path(__file__).resolve().parents[4]
TEMPLATE = ROOT / "CSA Template/NetSeg Change Scope Options - TEMPLATE - v0.1.docx"


def project(tmp_path):
    source = tmp_path / "assessment.docx"
    source.write_bytes(b"assessment")
    return {"key": "demo", "application": "Demo", "project_root": str(tmp_path),
            "working_docx": str(source)}


def test_prepare_ready_and_reproducible(tmp_path):
    p = project(tmp_path)
    proposal, result = prepare_scope(project=p, environment="UAT", template_path=TEMPLATE,
                                     facts={"host_groups": [], "scope_items": [], "document_owner": "Team"})
    assert proposal is not None and result["status"] == "READY"
    assert proposal.source_hash.startswith("sha256:")


def test_prepare_missing_environment_is_blocked(tmp_path):
    proposal, result = prepare_scope(project=project(tmp_path), environment=None, template_path=TEMPLATE)
    assert proposal is None and result["status"] == "BLOCKED"


def test_prefill_keeps_hashes(tmp_path):
    p = project(tmp_path)
    proposal, result = prepare_scope(project=p, environment="PRD", template_path=TEMPLATE,
                                     facts={"host_groups": [], "scope_items": [], "document_owner": "Team"})
    assert proposal is not None
    fields = prefill(type("Context", (), {"facts": {}, "system_name": "Demo", "environment": "PRD",
        "source_document": "assessment.docx", "source_hash": "sha256:a", "template_hash": "sha256:b",
        "source_refs": [], "open_items": []})())
    assert fields["fields"]["source_hash"] == "sha256:a"

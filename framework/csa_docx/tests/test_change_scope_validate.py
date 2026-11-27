from docx import Document

from csa_docx.change_scope.contract import LifecycleState, ProjectInput, ScopeItem, ScopeProposal
from csa_docx.change_scope.validate import unresolved_value_classes, validate_proposal
from csa_docx.change_scope.template_manifest import build_template_manifest
from csa_docx.change_scope.writer import build_scope_docx


def test_unresolved_values_are_classified_by_provenance():
    proposal = ScopeProposal(
        "demo", "UAT", "Demo", "source", "template",
        project_inputs=[ProjectInput("document_owner", "TBC — project input required", required_for_build=True)],
        items=[ScopeItem("SR1", "DNS", decision_required=True)],
    )

    result = unresolved_value_classes(proposal, template_text="[GUIDANCE: confirm the rating]")

    assert result["project_inputs"][0]["code"] == "PROJECT_INPUT_UNRESOLVED"
    assert result["csa_not_established"][0]["code"] == "CSA_MAPPING_UNRESOLVED"
    assert result["template_guidance"][0]["code"] == "TEMPLATE_GUIDANCE_REMAINS"


def test_validation_reports_unresolved_csa_mapping_separately():
    proposal = ScopeProposal("demo", "UAT", "Demo", "source", "template",
                             items=[ScopeItem("SR1", "DNS", decision_required=True)])

    result = validate_proposal(proposal)

    assert result["unresolved"]["csa_not_established"][0]["field"] == "SR1"
    assert any(error["code"] == "CSA_MAPPING_UNRESOLVED" for error in result["errors"])


def test_writer_allows_reviewable_draft_but_blocks_issued_output(tmp_path):
    template = tmp_path / "template.docx"
    draft = tmp_path / "draft.docx"
    issued = tmp_path / "issued.docx"
    doc = Document()
    doc.add_paragraph("Change Scope")
    doc.save(template)
    proposal = ScopeProposal("demo", "UAT", "Demo", "source",
                             build_template_manifest(template).template_hash,
                             items=[ScopeItem("SR1", "DNS", decision_required=True)])
    proposal.state = LifecycleState.DRAFT_READY

    assert build_scope_docx(proposal, template, draft).is_file()
    proposal.state = LifecycleState.DRAFT_READY
    try:
        build_scope_docx(proposal, template, issued, issued=True)
    except ValueError as exc:
        assert "CSA-derived mappings are unresolved" in str(exc)
    else:
        raise AssertionError("issued output must be blocked when CSA mappings are unresolved")

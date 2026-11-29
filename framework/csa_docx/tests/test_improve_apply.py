from pathlib import Path

import pytest

from csa_docx.improve_lane import apply_proposal
from csa_docx import improve_apply


def context_for(path: Path):
    from hashlib import sha256
    return {"section_key": "3.4", "document_hash": "sha256:" + sha256(path.read_bytes()).hexdigest(),
            "answer_text": "The current answer.", "supporting_evidence_ids": [],
            "new_evidence": [{"evidence_id": "E-004"}], "related_evidence": []}


def proposal():
    return {"section_key": "3.4", "base_document_hash": "sha256:placeholder", "status": "improve",
            "edits": [{"block_id": "B1", "operation": "replace_sentence", "before": "The current answer.",
                       "after": "The improved answer.", "reason": "Correct the named gap.", "evidence_ids": ["E-004"]}],
            "rating_decision": "keep", "evidence_ids": []}


def test_apply_creates_backup_and_changes_only_the_bounded_text(tmp_path):
    document = tmp_path / "assessment.txt"
    document.write_text("3.4 Time\nThe current answer.\n3.5 DNS\nLeave this alone.\n", encoding="utf-8")
    context = context_for(document)
    payload = proposal(); payload["base_document_hash"] = context["document_hash"]
    result = apply_proposal(document, payload, context, tmp_path / "backups")
    assert result["status"] == "OK"
    assert document.read_text(encoding="utf-8") == "3.4 Time\nThe improved answer.\n3.5 DNS\nLeave this alone.\n"
    assert Path(result["backup"]).is_file()


def test_apply_refuses_document_drift_without_mutation(tmp_path):
    document = tmp_path / "assessment.txt"
    document.write_text("3.4 Time\nThe current answer.\n", encoding="utf-8")
    context = context_for(document)
    payload = proposal(); payload["base_document_hash"] = context["document_hash"]
    document.write_text("3.4 Time\nA newer answer.\n", encoding="utf-8")
    with pytest.raises(ValueError, match="changed since"):
        apply_proposal(document, payload, context, tmp_path / "backups")
    assert list((tmp_path / "backups").glob("*")) == []


def test_rating_input_includes_answer_sheet_traceability_without_requiring_docx_ids(tmp_path):
    document = tmp_path / "assessment.txt"
    document.write_text("3.4 Time\nThe current answer.\n", encoding="utf-8")
    cards = tmp_path / "cards"
    cards.mkdir()
    (cards / "GEN.json").write_text('{"questions":[{"id":"B1"}]}', encoding="utf-8")
    (cards / "GEN.answer.md").write_text("## B1\nFacts:\n- Host fact (E-004)\n", encoding="utf-8")
    text, ids = __import__("csa_docx.improve_apply", fromlist=["_rating_input"])._rating_input(
        tmp_path, "GEN", document, {"section_key": "3.4"})
    assert ids == ["B1"]
    assert "ANSWER-SHEET TRACEABILITY" in text
    assert "E-004" in text
    assert "must not be recommended as a document-text edit" in text


def test_apply_hydrates_verified_proposal_ids_missing_from_context(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (work / "evidence-matrix.csv").write_text("evidence_id\nE-3093\n", encoding="utf-8")
    monkeypatch.setattr(improve_apply.evidence_live, "get_verified_evidence",
                        lambda matrix: [{"evidence_id": "E-3093", "claim": "Verified ClearSCADA evidence"}])
    context = {"supporting_evidence_ids": [], "subsection_data": {"available_evidence_ids": []}}
    proposal = {"evidence_ids": ["E-3093"], "edits": []}
    hydrated = improve_apply.hydrate_context_evidence(work, context, proposal)
    assert "E-3093" in hydrated["supporting_evidence_ids"]
    assert "E-3093" in hydrated["subsection_data"]["available_evidence_ids"]
    assert hydrated["subsection_data"]["available_evidence"][0]["evidence_id"] == "E-3093"

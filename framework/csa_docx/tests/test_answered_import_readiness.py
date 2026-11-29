import json
from pathlib import Path

from csa_docx.section_state import project


def test_imported_state_is_ready_for_improve(tmp_path: Path):
    cards = tmp_path / "cards"
    cards.mkdir()
    (cards / "NET.IMPORT.json").write_text(json.dumps({
        "state": "ready-for-improve",
        "provenance": {"label": "document-imported baseline", "source_document_hash": "sha256:x"},
        "rating": {"assessment_status": "unresolved", "quality_status": "unrated"},
        "warnings": ["revalidate evidence"],
    }))
    state = project(tmp_path, "NET")
    assert state["draft_state"] == "answered-imported"
    assert state["eligible_for_improve"] is True
    assert state["provenance"] == "document-imported baseline"


def test_missing_state_remains_not_answered(tmp_path: Path):
    assert project(tmp_path, "NET")["eligible_for_improve"] is False


def test_answer_again_leaves_imported_state_after_answer_sheet_changes(tmp_path: Path):
    cards = tmp_path / "cards"
    cards.mkdir()
    answer = cards / "NET.answer.md"
    answer.write_text("original answer\n", encoding="utf-8")
    import hashlib
    original_hash = "sha256:" + hashlib.sha256(answer.read_bytes()).hexdigest()
    (cards / "NET.manifest.json").write_text(json.dumps({"key": "NET"}))
    (cards / "NET.IMPORT.json").write_text(json.dumps({
        "state": "ready-for-improve",
        "outcome": "READY",
        "provenance": {"answer_sheet_hash": original_hash},
        "rating": {"quality_status": "rated"},
    }))

    answer.write_text("new Draft answer\n", encoding="utf-8")
    state = project(tmp_path, "NET")
    assert state["draft_state"] == "answered"
    assert state["provenance"] == "recorded"

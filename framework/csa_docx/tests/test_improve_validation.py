from csa_docx.improve_contract import ImprovementProposal
from csa_docx.improve_lane import validate_for_context


def test_recommendation_word_in_reason_does_not_reject_current_state_edit():
    proposal = {
        "section_key": "3.5", "base_document_hash": "sha256:doc", "status": "improve",
        "rating_decision": "keep", "evidence_ids": ["E-1"],
        "edits": [{"block_id": "B1", "operation": "replace_sentence",
                   "before": "Observed text", "after": "Revised observed text",
                   "reason": "This recommendation is deliberately not included.",
                   "evidence_ids": ["E-1"]}],
    }
    assert not any("future-state" in error for error in validate_for_context(
        proposal, {"section_key": "3.5", "document_hash": "sha256:doc",
                   "answer_text": "Observed text", "supporting_evidence_ids": ["E-1"]}))
from csa_docx.improve_lane import check, validate_for_context


def context(**overrides):
    value = {
        "section_key": "3.4",
        "document_hash": "sha256:current",
        "answer_text": "The system uses the primary time source.",
        "supporting_evidence_ids": ["E-001"],
        "new_evidence": [{"evidence_id": "E-004", "source": "capture.txt"}],
        "related_evidence": [],
    }
    value.update(overrides)
    return value


def proposal(**overrides):
    value = {
        "section_key": "3.4",
        "base_document_hash": "sha256:current",
        "status": "improve",
        "edits": [{
            "block_id": "B1", "operation": "insert_after",
            "before": "The system uses the primary time source.",
            "after": "The system also has a fallback time source.",
            "reason": "Add the verified fallback detail.", "evidence_ids": ["E-004"],
        }],
        "rating_decision": "keep", "evidence_ids": [],
    }
    value.update(overrides)
    return value


def test_validates_against_current_context():
    result = check(proposal(), context())
    assert result["valid"] is True
    assert result["errors"] == []


def test_changed_edit_must_trace_to_a_diagnostic_when_findings_are_supplied():
    errors = validate_for_context(proposal(), {**context(), "improvement_findings": [{"id": "rating:B1"}]})
    assert "B1: changed edits must address a supplied rating, reader or gap finding" in errors
    assert not validate_for_context(proposal(edits=[{
        "block_id": "B1", "operation": "insert_after",
        "before": "The system uses the primary time source.",
        "after": "The fallback is also recorded.", "reason": "Address rating finding.",
        "evidence_ids": ["E-004"], "addresses": ["rating:B1"],
    }]), {**context(), "improvement_findings": [{"id": "rating:B1"}]})


def test_accepts_evidence_from_complete_subsection_pack():
    result = check(proposal(evidence_ids=["E-002"], edits=[{
        "block_id": "B1", "operation": "insert_after",
        "before": "The system uses the primary time source.",
        "after": "The current subsection evidence also records the fallback source.",
        "reason": "Restore a supported subsection fact.", "evidence_ids": ["E-002"],
    }]), context(subsection_data={"available_evidence_ids": ["E-002"]}))
    assert result["valid"] is True


def test_stale_hash_and_wrong_section_are_refused():
    errors = validate_for_context(proposal(base_document_hash="sha256:old", section_key="3.5"), context())
    assert "proposal section_key does not match the context" in errors
    assert "proposal base_document_hash is stale" in errors


def test_edit_must_anchor_in_current_answer():
    errors = validate_for_context(proposal(edits=[{
        "block_id": "B1", "operation": "replace_sentence", "before": "Text no longer present",
        "after": "Replacement", "reason": "Correction", "evidence_ids": ["E-004"],
    }]), context())
    assert "B1: before text is not in the current answer" in errors


def test_unknown_evidence_and_future_state_are_refused():
    errors = validate_for_context(proposal(edits=[{
        "block_id": "B1", "operation": "insert_after",
        "before": "The system uses the primary time source.",
        "after": "The system should use a new future state source.",
        "reason": "Recommendation", "evidence_ids": ["E-999"],
    }]), context())
    assert any("outside the supplied context" in error for error in errors)
    assert "B1: future-state recommendations are not current-state edits" in errors


def test_not_met_cannot_rest_only_on_absence():
    errors = validate_for_context(proposal(
        rating_decision="change", new_rating="Not Met", rating_basis="No evidence was found",
        evidence_ids=["E-001"], edits=[{
            "block_id": "B1", "operation": "keep",
            "before": "The system uses the primary time source.",
            "reason": "Retain the current fact", "evidence_ids": [],
        }]
    ), context())
    assert "Not Met cannot be based only on an absence of evidence" in errors


def test_every_rating_recommendation_must_be_addressed():
    rated = context(
        rating_summary={"improve": {"B1": ["cite the host row", "name the owner"]}},
        rating_recommendations=[
            {"id": "rating:B1.1", "block": "B1", "text": "cite the host row"},
            {"id": "rating:B1.2", "block": "B1", "text": "name the owner"},
        ],
        improvement_findings=[{"id": "rating:B1"}],
    )
    errors = validate_for_context(proposal(edits=[{
        "block_id": "B1", "operation": "insert_after",
        "before": "The system uses the primary time source.",
        "after": "The host row is also recorded.", "reason": "Add the cited host detail.",
        "evidence_ids": ["E-004"], "addresses": ["rating:B1.1"],
    }]), rated)
    assert "rating:B1.2: rating recommendation is not addressed" in errors


def test_rating_recommendation_can_be_explicitly_deferred():
    rated = context(
        rating_recommendations=[{"id": "rating:B1.1", "block": "B1", "text": "name the owner"}],
        improvement_findings=[{"id": "rating:B1"}],
    )
    errors = validate_for_context(proposal(edits=[{
        "block_id": "B1", "operation": "insert_after",
        "before": "The system uses the primary time source.",
        "after": "The host row is also recorded.", "reason": "Add the cited host detail.",
        "evidence_ids": ["E-004"], "addresses": [],
    }], remaining_questions=["rating:B1.1: no supplied evidence identifies the inventory owner."]), rated)
    assert "B1: changed edits must address a supplied rating, reader or gap finding" in errors
    assert not any("rating:B1.1: rating recommendation is not addressed" in error for error in errors)


def test_unanchored_rating_recommendation_can_be_deferred():
    rated = context(
        rating_recommendations=[{
            "id": "rating:B1.1", "block": "B1", "text": "replace 'Not Applicable' with 'Not Met'",
            "evidence_ids": "", "quoted_text": "Not Applicable || Not Met", "must_edit": "true",
        }],
    )
    errors = validate_for_context(proposal(remaining_questions=[{"id": "rating:B1.1", "reason": "No evidence."}]), rated)
    assert not any("rating:B1.1" in error for error in errors)


def test_replacement_recommendation_uses_old_text_as_anchor():
    rated = context(
        answer_text="The rating is Not Met.",
        rating_recommendations=[{
            "id": "rating:B1.1", "block": "B1", "text": "replace 'Not Applicable' with 'Not Met'",
            "evidence_ids": "", "quoted_text": "Not Applicable || Not Met", "must_edit": "true",
        }],
    )
    errors = validate_for_context(proposal(remaining_questions=[{
        "id": "rating:B1.1", "reason": "The requested old text is not present."
    }]), rated)
    assert not any("rating:B1.1" in error for error in errors)


def test_named_available_evidence_recommendation_cannot_be_deferred():
    rated = context(
        subsection_data={"available_evidence_ids": ["E-004"]},
        rating_recommendations=[{
            "id": "rating:B1.1", "block": "B1", "text": "cite E-004 for the host row",
            "evidence_ids": "E-004", "quoted_text": "", "must_edit": "false",
        }],
    )
    errors = validate_for_context(proposal(remaining_questions=[{"id": "rating:B1.1", "reason": "Deferred."}]), rated)
    assert "rating:B1.1: actionable rating recommendation must be implemented by a changed edit" in errors


def test_citation_without_supplied_evidence_can_remain_open():
    rated = context(
        rating_recommendations=[{
            "id": "rating:B1.1", "block": "B1", "text": "cite evidence for the ownership row",
            "evidence_ids": "", "quoted_text": "", "must_edit": "true",
        }],
    )
    errors = validate_for_context(proposal(remaining_questions=[{"id": "rating:B1.1", "reason": "No verified ownership evidence."}]), rated)
    assert not any("rating:B1.1" in error for error in errors)

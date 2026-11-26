from csa_docx.change_scope.contract import (
    ChangeScopeContext,
    LifecycleError,
    LifecycleState,
    ScopeItem,
    ScopeProposal,
    SourceRef,
)


def proposal(**overrides):
    value = dict(project_key="traction-scada", environment="PRD", system_name="Traction Scada",
                 source_hash="sha256:source", template_hash="sha256:template")
    value.update(overrides)
    return ScopeProposal(**value)


def test_contract_preserves_provenance_and_round_trips():
    ref = SourceRef(kind="evidence", label="E-001", source="evidence-matrix.csv",
                    evidence_ids=("E-001",), status="VERIFIED")
    item = ScopeItem(item_id="SR1", title="DNS", applicability="Applies", source_refs=(ref,),
                     decision_required=False)
    value = proposal(items=[item])
    restored = ScopeProposal.from_dict(value.to_dict())
    assert restored.items[0].source_refs[0].evidence_ids == ("E-001",)
    assert restored.content_hash == value.content_hash


def test_environment_is_explicit_and_restricted():
    try:
        proposal(environment="")
    except ValueError as error:
        assert "UAT or PRD" in str(error)
    else:
        raise AssertionError("blank environment must be rejected")


def test_lifecycle_rejects_invalid_transition():
    value = proposal()
    try:
        value.transition(LifecycleState.BUILT)
    except LifecycleError:
        pass
    else:
        raise AssertionError("not-prepared must not jump straight to built")


def test_lifecycle_accepts_normal_draft_path_and_detects_stale_sources():
    value = proposal()
    value.transition(LifecycleState.READY_TO_DRAFT)
    value.transition(LifecycleState.DRAFTING)
    value.transition(LifecycleState.DRAFT_READY)
    assert value.is_stale(source_hash="sha256:source", template_hash="sha256:template") is False
    assert value.is_stale(source_hash="sha256:new", template_hash="sha256:template") is True


def test_context_requires_environment_and_serialises_open_state():
    context = ChangeScopeContext(project_key="utcdtc", environment="UAT", system_name="UTC DTC",
                                 source_document="assessment.docx", source_hash="sha256:a",
                                 template_path="scope.docx", template_hash="sha256:b")
    assert context.to_dict()["schema_version"] == "change-scope-v1"

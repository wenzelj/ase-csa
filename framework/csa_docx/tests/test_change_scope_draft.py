from csa_docx.change_scope.contract import ChangeScopeContext, ScopeProposal, SourceRef, LifecycleState
from csa_docx.change_scope.draft import draft_scope_batch

def test_draft_rejects_unsupported_evidence():
    ctx = ChangeScopeContext("x", "UAT", "Demo", "a.docx", "sha256:a", "t.docx", "sha256:b",
                             source_refs=[SourceRef("doc", "CSA", "a.docx", ("E1",))])
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b")
    p.state = LifecycleState.READY_TO_DRAFT
    def model(_):
        return {"items": [{"item_id": "SR1", "title": "x", "source_refs": [{"kind":"doc","label":"x","source":"a","evidence_ids":["E2"]}]}]}
    try:
        draft_scope_batch(ctx, p, "sr", model)
    except ValueError as exc:
        assert "evidence" in str(exc)
    else:
        raise AssertionError("unsupported evidence was accepted")

from csa_docx.change_scope.contract import ChangeScopeContext, ScopeProposal, SourceRef, LifecycleState
from csa_docx.change_scope.contract import HostGroup, ScopeItem
from csa_docx.change_scope.draft import (draft_scope_batch, resolve_host_groups,
                                          resolve_scope_item)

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


def test_resolve_complete_host_group_section():
    ref = SourceRef("database", "accepted scope", "csa.sqlite", ("E1",), status="VERIFIED")
    ctx = ChangeScopeContext("x", "UAT", "Demo", "a.docx", "sha256:a", "t.docx", "sha256:b",
                             host_groups=[HostGroup("G01", ("uat-app-01",), "Perth", "Application", "VM", (ref,))])
    result = resolve_host_groups(ctx)
    assert result["section"] == "host-groups"
    assert result["values"][0]["hosts"] == ["uat-app-01"]
    assert result["source_refs"][0]["evidence_ids"] == ["E1"]
    assert result["unresolved_decisions"] == []


def test_resolve_scope_item_marks_unresolved_dependency():
    item = ScopeItem("SR1", "DNS", depends_on=("DNS-01",), source_refs=())
    ctx = ChangeScopeContext("x", "UAT", "Demo", "a.docx", "sha256:a", "t.docx", "sha256:b")
    result = resolve_scope_item(ctx, item)
    assert result["unresolved_decisions"][0]["field"] == "dependency:DNS-01"
    assert result["unresolved_decisions"][0]["status"] == "decision-required"

from csa_docx.change_scope.contract import ChangeScopeContext, ScopeProposal, SourceRef, LifecycleState
from csa_docx.change_scope.contract import HostGroup, ScopeItem
from csa_docx.change_scope.draft import (draft_scope_batch, resolve_host_groups,
                                          resolve_scope_item, build_open_items)
from csa_docx.change_scope.validate import validate_open_items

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


def test_open_item_requires_owner():
    p = ScopeProposal("x", "UAT", "Demo", "a", "b")
    from csa_docx.change_scope.contract import OpenItem
    p.open_items = [OpenItem("q")]
    assert any(error["code"] == "OPEN_ITEM_MISSING_OWNER"
               for error in validate_open_items(p)["errors"])


def test_open_item_covers_missing_dependency_and_catalogue_applicability():
    item = ScopeItem("SR1", "DNS", depends_on=("DNS-01",))
    p = ScopeProposal("x", "UAT", "Demo", "a", "b", items=[item])
    items = build_open_items(ChangeScopeContext("x", "UAT", "Demo", "a.docx", "a", "t.docx", "b"), p)
    questions = " ".join(open_item.question for open_item in items)
    assert "dependency DNS-01" in questions
    assert "catalogue applicability" in questions
    assert validate_open_items(p)["status"] == "READY"


def test_closed_open_item_is_preserved_without_regeneration():
    from csa_docx.change_scope.contract import OpenItem
    closed = OpenItem("[SR1] Confirm catalogue applicability for SR1 (Applies or N/A).",
                      owner="owner", status="closed")
    p = ScopeProposal("x", "UAT", "Demo", "a", "b", items=[ScopeItem("SR1", "DNS")],
                      open_items=[closed])
    result = build_open_items(ChangeScopeContext("x", "UAT", "Demo", "a.docx", "a", "t.docx", "b"), p)
    assert [item.status for item in result if "catalogue applicability" in item.question] == ["closed"]

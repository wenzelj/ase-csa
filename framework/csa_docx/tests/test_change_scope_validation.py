from csa_docx.change_scope.contract import ScopeProposal, HostGroup, ScopeItem, ClaimRef
from csa_docx.change_scope.validate import validate_proposal
from csa_docx.change_scope.contract import ChangeScopeContext, SourceFact, SourceRef
from csa_docx.change_scope.draft import map_catalogue_items

def test_missing_catalogue_blocks():
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b")
    result = validate_proposal(p)
    assert result["status"] == "BLOCKED"
    assert any(x["code"] == "MISSING_CATALOGUE_ITEM" for x in result["errors"])

def test_duplicate_groups_block():
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b",
                      host_groups=[HostGroup("G1"), HostGroup("G1")])
    result = validate_proposal(p)
    assert any(x["code"] == "DUPLICATE_HOST_GROUP" for x in result["errors"])


def test_duplicate_catalogue_item_blocks():
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b",
                      items=[ScopeItem("UR1.1", "x"), ScopeItem("UR1.1", "x")])
    result = validate_proposal(p)
    assert any(x["code"] == "DUPLICATE_CATALOGUE_ITEM" for x in result["errors"])


def test_na_requires_reason_and_applies_requires_verified_mapping():
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b", items=[
        ScopeItem("UR1.1", "x", applicability="N/A"),
        ScopeItem("UR1.2", "x", applicability="Applies", host_groups=("G1",),
                  stakeholders=("owner",), operational_impact="impact")])
    result = validate_proposal(p)
    codes = {error["code"] for error in result["errors"]}
    assert {"MISSING_NA_REASON", "MISSING_EVIDENCE"} <= codes


def test_only_verified_dependency_creates_sr12():
    ref = SourceRef("discovery", "dependency row", "rows.csv", ("E1",), status="VERIFIED")
    context = ChangeScopeContext("x", "UAT", "Demo", "a.docx", "a", "t.docx", "b",
                                 fact_groups={
                                     "dependencies": [SourceFact("ERP", {"name": "ERP"}, (ref,), "VERIFIED"),
                                                      SourceFact("Guess", {"name": "Guess"}, (ref,), "UNCONFIRMED")]
                                 })
    p = ScopeProposal("x", "UAT", "Demo", "a", "b")
    map_catalogue_items(context, p)
    assert [item.item_id for item in p.items] == ["SR12"]
    assert p.items[0].depends_on == ("ERP",)


def test_appendix_addresses_must_match_item():
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b",
                      items=[ScopeItem("UR1.1", "x", sep_ids=("B1",))],
                      traceability=[{"item_id": "UR1.1", "addresses": ["B2"]}])
    result = validate_proposal(p)
    assert any(x["code"] == "TRACEABILITY_MISMATCH" for x in result["errors"])


def test_valid_claim_has_evidence_coverage(tmp_path):
    source = tmp_path / "evidence.csv"
    source.write_text("E1,verified\n")
    ref = SourceRef("CSA", "CSA evidence", str(source), ("E1",), anchor="@H1",
                    status="VERIFIED", source_hash="sha256:current")
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b",
                      claims=[ClaimRef("C1", "The host is in scope.", (ref,))])
    result = validate_proposal(p, current_source_hash="sha256:current")
    assert result["claim_coverage"] == {"claims": 1, "supported": 1, "coverage": 1.0}
    assert not any(result["claim_findings"].values())


def test_unsupported_claim_blocks_and_is_reported_separately(tmp_path):
    source = tmp_path / "evidence.csv"
    source.write_text("E1,unconfirmed\n")
    ref = SourceRef("CSA", "CSA evidence", str(source), ("E1",), status="UNCONFIRMED")
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b",
                      claims=[ClaimRef("C1", "An unsupported statement.", (ref,))])
    result = validate_proposal(p)
    assert result["status"] == "BLOCKED"
    assert result["claim_findings"]["unsupported"][0]["code"] == "CLAIM_UNSUPPORTED_EVIDENCE"


def test_stale_claim_source_hash_blocks(tmp_path):
    source = tmp_path / "evidence.csv"
    source.write_text("E1,old\n")
    ref = SourceRef("CSA", "CSA evidence", str(source), ("E1",), status="VERIFIED",
                    source_hash="sha256:old")
    p = ScopeProposal("x", "UAT", "Demo", "sha256:a", "sha256:b",
                      claims=[ClaimRef("C1", "A stale statement.", (ref,))])
    result = validate_proposal(p, current_source_hash="sha256:new")
    assert result["status"] == "BLOCKED"
    assert result["claim_findings"]["stale"][0]["code"] == "CLAIM_SOURCE_STALE"

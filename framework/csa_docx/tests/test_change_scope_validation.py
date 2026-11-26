from csa_docx.change_scope.contract import ScopeProposal, HostGroup, ScopeItem
from csa_docx.change_scope.validate import validate_proposal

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

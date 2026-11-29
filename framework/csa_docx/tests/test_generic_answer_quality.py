from csa_docx import answer_sheet
from csa_docx.v2repo import subsection_contract as SC


def _card():
    return {
        "questions": [{"id": "B1", "kind": "register",
                       "columns": ["Host(s)", "Site / Location", "Role"]}],
        "host_register": {"groups": [{"role": "operator", "hosts": ["APP01", "NODE-7"], "sites": ["North"]}],
                           "uncaptured": []},
        "evidence": {"B1": {"rows": [{"id": "E-1", "status": "VERIFIED",
                                          "claim": "APP01 has an observed connection to a directory service."}]}},
    }


def test_host_register_parity_uses_card_names_not_hostname_format():
    sheet = {"B1": {"rows": [["Host(s)", "Site / Location", "Role"],
                               ["APP01, NODE-7", "North", "operator"]],
                     "facts": [], "bullets": [], "summary": "", "story": "", "text": []}}
    assert answer_sheet.host_register_parity_checks(sheet, _card()) == []


def test_host_register_parity_reports_missing_host_and_field():
    sheet = {"B1": {"rows": [["Host(s)", "Site / Location", "Role"],
                               ["APP01", "", "operator"]],
                     "facts": [], "bullets": [], "summary": "", "story": "", "text": ""}}
    codes = {x["code"] for x in answer_sheet.host_register_parity_checks(sheet, _card())}
    assert {"HOST_REGISTER_INCOMPLETE", "HOST_REGISTER_FIELD_MISSING"} <= codes


def test_evidence_consistency_rejects_broken_range_and_warns_on_broad_absence():
    card = {"evidence": {"B1": {"rows": [{"id": "E-1", "status": "VERIFIED",
                                               "claim": "APP01 has an observed connection."}]}}}
    sheet = {"B1": {"rows": [], "facts": [], "bullets": [], "summary": "",
                     "story": "", "text": "No connection is documented ( through)."}}
    findings = answer_sheet.evidence_consistency_checks(sheet, card)
    codes = {x["code"] for x in findings}
    assert "MALFORMED_CITATION" in codes
    assert "NEGATIVE_CLAIM_CONTRADICTED" in codes


def test_asset_inventory_contract_is_topic_generic():
    assert SC.specialisation_for("GEN") is not None
    contract = SC.build("GEN", "Which assets and dependencies are recorded?",
                        specialised=True, specialised_body=SC.specialisation_for("GEN"))
    assert contract["classification"] == "specialised"
    assert any("observed dependencies or connections" in item for item in contract["body"]["answer"]["required_facts"])
    assert contract["widens_scope"] is False

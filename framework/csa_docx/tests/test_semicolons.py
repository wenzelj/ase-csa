"""No semicolons in text that lands in the CSA document."""
from csa_docx import answer_sheet as A
from csa_docx.check_change import semicolon_text


def test_check_change_finds_a_semicolon_in_prose_and_in_a_current_state():
    assert semicolon_text("The hosts take time from IT; no OT source exists.")
    assert semicolon_text("All hosts use enterprise DNS; there is no fallback. | Not Met")
    assert semicolon_text("Plain sentence. | Met") is None


def test_check_change_leaves_data_tables_alone():
    assert semicolon_text("Resolvers | 10.1.1.1; 10.1.1.2 | all captured hosts") is None


def test_draft_lane_refuses_a_semicolon_in_text():
    card = {"questions": [{"id": "B1", "kind": "requirement"}], "evidence": {}}
    sheet = A.parse("## B1 Time\nFacts:\n- The log server takes time from ROTPRDSRV122. (E-001) {observed; ROTPRDLOG102}\n"
                    "Text:\nThe log server takes time from an enterprise domain controller; no OT source exists.\n"
                    "Rating: Not Met\nRating reason: No OT source was identified.\n")
    res = A.validate(sheet, card, draft=True)
    assert res["status"] == "ERROR" and any(f["code"] == "SEMICOLON" for f in res["findings"])
    ok = A.parse("## B1 Time\nFacts:\n- The log server takes time from ROTPRDSRV122. (E-001) {observed; ROTPRDLOG102}\n"
                 "Text:\nThe log server takes time from an enterprise domain controller. No OT source was identified.\n"
                 "Rating: Not Met\nRating reason: No OT source was identified.\n")
    assert not any(f["code"] == "SEMICOLON" for f in A.validate(ok, card, draft=True)["findings"])


def test_no_ids_strips_bracketed_evidence_ids_without_leaving_brackets():
    # Evidence IDs are stripped; the brackets/parens that held them go with them,
    # so no [] or [,,] artifacts reach the document.
    assert A.no_ids("events [E-487]") == "events"
    assert A.no_ids("[E-218, E-219, E-220, E-221]") == ""
    assert A.no_ids("hosts [E-043, E-097] use AD") == "hosts use AD"
    assert A.no_ids("all 12 captured hosts, indexed discovery searches [E-468]") == "all 12 captured hosts, indexed discovery searches"
    assert A.no_ids("enterprise NTP (E-063, E-112)") == "enterprise NTP"
    # Brackets that carry real content are left alone.
    assert A.no_ids("keep [Optional note: x]") == "keep [Optional note: x]"


def test_inline_basis_and_scope_are_internal_metadata_only():
    sheet = A.parse(
        "## B1 DNS\nFacts:\n"
        "- Resolver tests succeeded on sampled hosts (E-001, E-002; basis=VERIFIED resolver captures, scope=sampled hosts).\n"
    )
    fact = sheet["B1"]["facts"][0]
    assert fact["text"] == "Resolver tests succeeded on sampled hosts"
    assert fact["ids"] == ["E-001", "E-002"]
    assert fact["basis"] == "observed"
    assert fact["scope"] == "sampled hosts"
    assert A.no_ids("Resolver tests succeeded (E-001, E-002; basis=VERIFIED resolver captures, scope=sampled hosts).") == "Resolver tests succeeded."
    assert A.no_ids(
        "The inventory records the named hosts. (Evidence: E-6044, E-6045. "
        "Basis: Machine Inventory entries. Scope: the named Traction SCADA and supporting hosts.)"
    ) == "The inventory records the named hosts."
    assert A.no_ids("Not established in the supplied evidence; scope=the requested system-wide fallback") == "Not established in the supplied evidence"
    assert A.no_ids("The inventory covers the named hosts. {observed; named hosts}") == "The inventory covers the named hosts."
    assert A.no_ids("The inventory covers the named hosts {observed") == "The inventory covers the named hosts"
    assert A.no_ids("The resolver result was not established {not_found") == "The resolver result was not established"
    assert A.no_ids("The supplied rows carry a provenance warning.") == "The supplied rows."
    assert A.has_document_metadata("Text with {not_found")
    assert not A.has_document_metadata("Plain CSA fact about the application.")


def test_all_supported_brace_markers_are_removed_from_customer_prose():
    for marker in ("documented", "observed", "stated", "conflicting", "inferred", "not_found", "unconfirmed"):
        text = f"The application is described in the supplied sources. {{{marker}; internal scope note}}"
        cleaned = A.no_ids(text)
        assert not A.has_document_metadata(cleaned), (marker, cleaned)


def test_legacy_square_bracket_provenance_is_parsed_and_normalised():
    sheet = A.parse(
        "## B1 DNS\nFacts:\n"
        "- DNS query tests succeeded on sampled hosts [E-001, E-002; basis=VERIFIED resolver captures, scope=sampled hosts]\n"
    )
    fact = sheet["B1"]["facts"][0]
    assert fact["ids"] == ["E-001", "E-002"]
    assert fact["basis"] == "observed"
    assert fact["scope"] == "sampled hosts"
    assert fact["text"] == "DNS query tests succeeded on sampled hosts"


def test_production_is_required_before_nonproduction_when_both_are_evidenced():
    card = {"questions": [{"id": "B1", "kind": "requirement"}]}
    sheet = {"B1": {"facts": [{"text": "Production and UAT hosts are recorded."}],
                     "summary": "UAT hosts are recorded.", "story": "The production estate is not described.", "text": ""}}
    findings = A.environment_coverage_checks(sheet, card)
    assert [f["code"] for f in findings] == ["ENVIRONMENT_COVERAGE"]


def test_register_without_prose_is_not_checked_for_environment_order():
    card = {"questions": [{"id": "B4", "kind": "register"}]}
    sheet = {"B4": {"facts": [{"text": "Production and UAT hosts are listed."}],
                     "summary": "", "story": "", "text": ""}}
    assert A.environment_coverage_checks(sheet, card) == []


def test_environment_priority_is_derived_before_answer_generation():
    card = {"questions": [{"id": "B1"}], "evidence": {"B1": {"rows": [
        {"claim": "Production SCADA server is recorded."},
        {"claim": "UAT SCADA server is recorded."},
    ]}}}
    assert A.environment_priority_questions(card) == ["B1"]

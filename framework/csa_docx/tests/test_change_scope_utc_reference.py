import json
from pathlib import Path
from csa_docx.change_scope.sources import _resolve_source

def test_explicit_source_selection_fixture():
    fixture = Path(__file__).parents[1] / "change_scope/fixtures/utc_dtc_reference.json"
    data = json.loads(fixture.read_text())
    assert data["selection_status"] == "BLOCKED_UNTIL_EXPLICIT_SOURCE"
    assert "KVM" in data["excluded_boundary"]
    assert _resolve_source(Path("/tmp"), {"working_docx": "/missing.docx"}, None)[1]

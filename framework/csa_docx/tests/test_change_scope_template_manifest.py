from pathlib import Path

from csa_docx.change_scope.template_manifest import build_template_manifest, scan_output


ROOT = Path(__file__).resolve().parents[4]
TEMPLATE = ROOT / "CSA Template" / "NetSeg Change Scope Options - TEMPLATE - v0.1.docx"


def test_template_manifest_finds_guidance_placeholders_and_catalogue():
    manifest = build_template_manifest(TEMPLATE)
    assert manifest.template_hash.startswith("sha256:")
    assert "SR1" in manifest.item_ids
    assert manifest.guidance_blocks()
    assert any("System Name" in value for value in manifest.unresolved())


def test_lookup_returns_stable_blocks_and_output_scan_is_deterministic():
    manifest = build_template_manifest(TEMPLATE)
    assert manifest.lookup("SR3")
    result = scan_output("hello [TBC] [GUIDANCE: remove]")
    assert result["placeholders"] == ["[TBC]"]
    assert result["guidance"] == ["[GUIDANCE: remove]"]

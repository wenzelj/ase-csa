from docx import Document
from csa_docx.change_scope.preview import preview_scope_docx

def test_preview_validates_package(tmp_path):
    path = tmp_path / "x.docx"; Document().save(path)
    result = preview_scope_docx(path)
    assert result["status"] == "READY"
    assert result["sha256"].startswith("sha256:")

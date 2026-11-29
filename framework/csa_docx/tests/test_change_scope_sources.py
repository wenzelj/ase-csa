from pathlib import Path

from csa_docx.change_scope.sources import build_context


def test_source_context_requires_explicit_environment_and_source(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    template = root / "scope.docx"
    source = root / "assessment.docx"
    template.write_bytes(b"template")
    source.write_bytes(b"source")
    project = {"key": "demo", "label": "Demo", "project_root": str(root), "working_docx": str(source)}
    context, result = build_context(project=project, environment="", template_path=template)
    assert context is None
    assert result["status"] == "BLOCKED"
    assert any(item["code"] == "ENVIRONMENT_REQUIRED" for item in result["diagnostics"])


def test_source_context_is_hashable_and_traceable(tmp_path):
    template = tmp_path / "scope.docx"
    source = tmp_path / "assessment.docx"
    template.write_bytes(b"template")
    source.write_bytes(b"source")
    project = {"key": "demo", "label": "Demo", "project_root": str(tmp_path), "working_docx": str(source)}
    context, result = build_context(project=project, environment="PRD", template_path=template,
                                    facts={"host_count": 2}, open_questions=[{"question": "Who owns it?"}])
    assert result["status"] == "READY"
    assert context is not None and context.source_hash.startswith("sha256:")
    assert context.open_items[0].question == "Who owns it?"


def test_ambiguous_sources_block_without_a_requested_choice(tmp_path):
    first = tmp_path / "a.docx"
    second = tmp_path / "b.docx"
    template = tmp_path / "scope.docx"
    for path in (first, second, template):
        path.write_bytes(b"doc")
    project = {"key": "demo", "label": "Demo", "project_root": str(tmp_path),
               "working_docx": str(first)}
    # A configured source is authoritative when present. An explicit different
    # source is required to choose the second document.
    context, result = build_context(project=project, environment="UAT", template_path=template,
                                    source_document=second)
    assert result["status"] == "READY"
    assert context is not None and Path(context.source_document) == second


def test_source_context_preserves_operational_dependency_provenance(tmp_path):
    template = tmp_path / "template.docx"; source = tmp_path / "assessment.docx"
    template.write_bytes(b"template"); source.write_bytes(b"source")
    project = {"key": "demo", "label": "Demo", "project_root": str(tmp_path),
               "working_docx": str(source)}
    context, result = build_context(
        project=project, environment="PRD", template_path=template,
        facts={"operational_dependencies": {
            "dns": {"value": "AD-integrated DNS", "status": "VERIFIED",
                    "evidence_ids": ["E-101"]},
            "backup": {"value": "Not established", "status": "OPEN",
                       "question": "Confirm backup service"}}})
    assert result["status"] == "READY"
    assert context is not None
    dns = context.fact_groups["dns"][0]
    assert dns.value == "AD-integrated DNS"
    assert dns.source_refs[0].evidence_ids == ("E-101",)
    assert context.fact_groups["backup"][0].value == "Not established"
    assert context.open_items[0].question == "Confirm backup service"

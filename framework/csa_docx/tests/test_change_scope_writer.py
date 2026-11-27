from pathlib import Path
from docx import Document
from csa_docx.change_scope.contract import (ChangeScopeContext, ScopeProposal, ScopeItem,
                                             HostGroup, SourceRef, LifecycleState)
from csa_docx.change_scope.draft import map_catalogue_items
from csa_docx.change_scope.template_manifest import build_template_manifest
from csa_docx.change_scope.writer import build_scope_docx

def test_writer_copies_template_and_replaces_fields(tmp_path):
    template = tmp_path / "template.docx"; out = tmp_path / "output.docx"
    doc = Document(); doc.add_paragraph("Change Scope [System Name] [UAT / PRD]"); doc.add_paragraph("[DD/MM/YYYY]"); doc.save(template)
    ref = SourceRef("doc", "assessment", "assessment.docx", ("E-001",), status="VERIFIED")
    ids = ["UR1.1", "UR1.2", "UR1.3", "UR3.1", "UR3.2", "UR3.3", "UR3.4", "UR3.5"] + [f"SR{i}" for i in range(1, 12)]
    items = [ScopeItem(i, i, "Applies", "supported", host_groups=("G1",), operational_impact="None", stakeholders=("Team",), source_refs=(ref,), decision_required=False) for i in ids]
    proposal = ScopeProposal("demo", "UAT", "Demo", "sha256:source", build_template_manifest(template).template_hash,
                             host_groups=[HostGroup("G1")], items=items, document_fields={"host_count": 1, "DD/MM/YYYY": "26/11/2026"})
    proposal.state = LifecycleState.READY_TO_BUILD
    assert build_scope_docx(proposal, template, out).is_file()
    assert "Demo" in " ".join(p.text for p in Document(out).paragraphs)

def test_writer_derives_host_count_and_sites_from_host_groups(tmp_path):
    template = tmp_path / "template.docx"; out = tmp_path / "output.docx"
    doc = Document(); doc.add_paragraph("Hosts: [n]; Sites: [sites]"); doc.save(template)
    groups = [HostGroup("G1", hosts=("host-a", "host-b"), site="Brisbane"),
              HostGroup("G2", hosts=("host-c",), site="Mackay"),
              HostGroup("G3", hosts=("host-d",), site="Brisbane")]
    proposal = ScopeProposal("demo", "UAT", "Demo", "sha256:source",
                             build_template_manifest(template).template_hash,
                             host_groups=groups)
    proposal.state = LifecycleState.READY_TO_BUILD

    build_scope_docx(proposal, template, out)

    text = " ".join(p.text for p in Document(out).paragraphs)
    assert "Hosts: 4" in text
    assert "Sites: Brisbane, Mackay" in text
    assert "TBC" not in text

def test_writer_preserves_explicit_host_summary_fields(tmp_path):
    template = tmp_path / "template.docx"; out = tmp_path / "output.docx"
    doc = Document(); doc.add_paragraph("Hosts: [n]; Sites: [sites]"); doc.save(template)
    groups = [HostGroup("G1", hosts=("host-a", "host-b"), site="Brisbane")]
    proposal = ScopeProposal("demo", "UAT", "Demo", "sha256:source",
                             build_template_manifest(template).template_hash,
                             host_groups=groups,
                             document_fields={"host_count": 99, "sites": "Explicit site"})
    proposal.state = LifecycleState.READY_TO_BUILD

    build_scope_docx(proposal, template, out)

    text = " ".join(p.text for p in Document(out).paragraphs)
    assert "Hosts: 99" in text
    assert "Sites: Explicit site" in text


def test_catalogue_host_groups_use_only_accepted_csa_groups():
    groups = [HostGroup("G01"), HostGroup("G02")]
    context = ChangeScopeContext("x", "UAT", "Demo", "a.docx", "a", "t.docx", "b",
                                 host_groups=groups,
                                 facts={"catalogue_mappings": [
                                     {"item_id": "SR1", "applicability": "Applies",
                                      "host_groups": ["G02"]},
                                     {"item_id": "SR2", "applicability": "Applies",
                                      "host_groups": ["G99"]},
                                 ]})
    proposal = ScopeProposal("x", "UAT", "Demo", "a", "b",
                             host_groups=groups,
                             items=[ScopeItem("SR1", "DNS"), ScopeItem("SR2", "NTP")])

    result = map_catalogue_items(context, proposal)

    assert result.items[0].host_groups == ("G02",)
    assert not result.items[0].decision_required
    assert result.items[1].host_groups == ()
    assert result.items[1].applicability == "Decision required"
    assert result.items[1].decision_required


def test_catalogue_writer_labels_unmapped_host_groups_as_decision_required(tmp_path):
    template = tmp_path / "template.docx"; out = tmp_path / "output.docx"
    doc = Document()
    table = doc.add_table(rows=2, cols=7)
    for cell, value in zip(table.rows[0].cells,
                           ("SR", "Title", "Applicability", "Host Groups", "Bundled With", "Effort", "Operating Team")):
        cell.text = value
    doc.save(template)
    proposal = ScopeProposal("demo", "UAT", "Demo", "sha256:source",
                             build_template_manifest(template).template_hash,
                             items=[ScopeItem("SR1", "DNS", "Decision required",
                                              reason="Confirm the applicable accepted CSA host groups.")])
    proposal.state = LifecycleState.READY_TO_BUILD

    build_scope_docx(proposal, template, out)

    row = Document(out).tables[0].rows[1]
    assert row.cells[3].text == "Decision required: confirm CSA host groups"


def test_writer_populates_operational_dependency_and_qualifies_missing_value(tmp_path):
    template = tmp_path / "template.docx"; out = tmp_path / "output.docx"
    doc = Document()
    doc.add_paragraph("DNS: [DNS]")
    doc.add_paragraph("Backup: [Backup]")
    doc.save(template)
    proposal = ScopeProposal(
        "demo", "PRD", "Demo", "sha256:source",
        build_template_manifest(template).template_hash,
        document_fields={"operational_dependencies": {
            "dns": "AD-integrated DNS", "backup": None}})
    proposal.state = LifecycleState.READY_TO_BUILD

    build_scope_docx(proposal, template, out)

    text = " ".join(p.text for p in Document(out).paragraphs)
    assert "DNS: AD-integrated DNS" in text
    assert "Backup: Not established in the Traction Scada CSA" in text

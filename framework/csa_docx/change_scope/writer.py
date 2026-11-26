"""Build a Change Scope DOCX from a validated proposal."""
from __future__ import annotations
import copy, hashlib, shutil, tempfile
from pathlib import Path
from typing import Any
from .contract import ScopeProposal, LifecycleState
from .template_manifest import build_template_manifest, scan_output
from .validate import validate_proposal

def _default_placeholder_value(placeholder: str, proposal: ScopeProposal) -> str:
    low = placeholder.casefold()
    if "system name" in low: return proposal.system_name
    if "uat / prd" in low or "prd / uat" in low: return proposal.environment
    if "dd/mm/yyyy" in low: return "26/11/2026"
    if placeholder == "[APP]": return proposal.system_name.upper().replace(" ", "-")
    host_count = sum(len(group.hosts) for group in proposal.host_groups)
    sites = ", ".join(sorted({group.site for group in proposal.host_groups if group.site}))
    if placeholder == "[n]": return str(host_count or "TBC")
    if placeholder == "[sites]": return sites or "TBC"
    if "host group ids" in low or placeholder == "[Groups]": return ", ".join(group.group_id for group in proposal.host_groups) or "TBC"
    if "hostname, hostname" in low: return "See Host Groups in Scope table"
    if "site (primary" in low: return "See Host Groups in Scope table"
    if "applies / n/a" in low or "decision required" in low: return "Decision required: confirm Applies or N/A during Word review"
    if "sep id" in low or "rating" in low: return "TBC — confirm CSA requirement mapping and rating"
    if "discovery required" in low or "depends on discovery" in low: return "TBC — confirm against Discovery Required register"
    if "none /" in low or "standalone outage" in low or "bundled with" in low: return "None / TBC — confirm during review"
    if "yes / no" in low or "team" in low or "name" in low or "owner" in low: return "TBC — project input required"
    if "~n" in low or "effort" in low: return "TBC — estimate during detailed planning"
    if placeholder == "[n]": return "TBC — confirm document value"
    return "TBC — confirm during Word review"


def _populate_host_group_table(document: Any, proposal: ScopeProposal) -> None:
    """Replace the template's example host-group rows with CSA-derived groups."""
    for table in document.tables:
        if not table.rows or table.rows[0].cells[0].text.strip() != "Host Group":
            continue
        prototype = copy.deepcopy(table.rows[1]._tr) if len(table.rows) > 1 else None
        for row in list(table.rows[1:]):
            table._tbl.remove(row._tr)
        for group in proposal.host_groups:
            if prototype is not None:
                row = copy.deepcopy(prototype)
                table._tbl.append(row)
                cells = table.rows[-1].cells
            else:
                cells = table.add_row().cells
            values = (group.group_id, ", ".join(group.hosts) or "TBC", group.site or "TBC",
                      group.role or "TBC", group.device_type or "TBC")
            for cell, value in zip(cells, values):
                cell.text = value
        return

def _replace_in_docx(path: Path, replacements: dict[str, str], remove_guidance: bool = True) -> None:
    from docx import Document
    doc = Document(path)
    def resolve(value: str) -> str:
        # Word collapses the run spacing used by this nested choice in the
        # template, so its manifest token is not byte-identical to the text
        # returned by python-docx. Resolve the choice after normal field
        # replacement so neither environment leaves a bracketed token.
        value = value.replace(
            "[A separate Change Scope Options document covers the [PRD / UAT]",
            "A separate Change Scope Options document covers the PRD environment."
            if replacements.get("[UAT / PRD]") == "UAT"
            else "A separate Change Scope Options document covers the UAT environment.",
        )
        return value
    for paragraph in list(doc.paragraphs):
        text = paragraph.text
        if remove_guidance and "[GUIDANCE:" in text:
            element = paragraph._element
            element.getparent().remove(element)
            continue
        value = text
        for old, new in sorted(replacements.items(), key=lambda pair: len(pair[0]), reverse=True):
            value = value.replace(old, new)
        value = resolve(value)
        if value != text:
            for run in paragraph.runs: run.text = ""
            if paragraph.runs: paragraph.runs[0].text = value
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in list(cell.paragraphs):
                    text = paragraph.text; value = text
                    if remove_guidance and "[GUIDANCE:" in text:
                        element = paragraph._element
                        element.getparent().remove(element)
                        continue
                    for old, new in sorted(replacements.items(), key=lambda pair: len(pair[0]), reverse=True):
                        value = value.replace(old, new)
                    value = resolve(value)
                    if value != text:
                        for run in paragraph.runs: run.text = ""
                        if paragraph.runs: paragraph.runs[0].text = value
    doc.save(path)

def build_scope_docx(proposal: ScopeProposal, template_path: str | Path, output_path: str | Path,
                     *, confirm_overwrite: bool = False) -> Path:
    if proposal.state not in {LifecycleState.READY_TO_BUILD, LifecycleState.DRAFT_READY}:
        raise ValueError(f"proposal is not ready to build: {proposal.state.value}")
    template = Path(template_path).resolve(); output = Path(output_path).resolve()
    manifest = build_template_manifest(template)
    if proposal.template_hash != manifest.template_hash: raise ValueError("stale template manifest")
    check = validate_proposal(proposal)
    if check["status"] == "BLOCKED": raise ValueError("proposal validation blocked: " + str(check["errors"]))
    if output.exists() and not confirm_overwrite: raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="scope-", suffix=".docx", dir=output.parent, delete=False) as temp:
        scratch = Path(temp.name)
    try:
        shutil.copy2(template, scratch)
        fields = {"[System Name]": proposal.system_name, "[ System   Name ]": proposal.system_name,
                  "[UAT / PRD]": proposal.environment, "[ UAT / PRD ]": proposal.environment,
                  "[n]": str(proposal.document_fields.get("host_count", "TBC")),
                  "[sites]": str(proposal.document_fields.get("sites", "TBC"))}
        fields.update({f"[{k}]": str(v) for k, v in proposal.document_fields.items()})
        # A template may contain guidance-authored placeholders whose exact
        # wording is not a stable field name.  The preparation layer may carry
        # an explicit placeholder map for these values; keeping it separate
        # from normal document fields preserves provenance and avoids guessing.
        explicit = proposal.document_fields.get("__placeholder_map__", {})
        if isinstance(explicit, dict):
            fields.update({str(key): str(value) for key, value in explicit.items()})
        for block in manifest.blocks:
            for placeholder in block.placeholders:
                fields.setdefault(placeholder, _default_placeholder_value(placeholder, proposal))
        _replace_in_docx(scratch, fields)
        document = __import__('docx').Document(scratch)
        _populate_host_group_table(document, proposal)
        document.save(scratch)
        document = __import__('docx').Document(scratch)
        texts = [p.text for p in document.paragraphs]
        texts += [p.text for table in document.tables for row in table.rows for cell in row.cells for p in cell.paragraphs]
        remaining = scan_output(" ".join(texts))
        if remaining["guidance"] or remaining["placeholders"]: raise ValueError("unresolved template content remains")
        scratch.replace(output)
    finally:
        if scratch.exists(): scratch.unlink()
    proposal.output_hash = "sha256:" + hashlib.sha256(output.read_bytes()).hexdigest()
    proposal.state = LifecycleState.BUILT
    return output

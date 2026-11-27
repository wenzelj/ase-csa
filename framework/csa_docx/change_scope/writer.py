"""Build a Change Scope DOCX from a validated proposal."""
from __future__ import annotations
import copy, hashlib, shutil, tempfile
import re
from pathlib import Path
from typing import Any
from .contract import ScopeProposal, LifecycleState
from .template_manifest import build_template_manifest, scan_output
from .validate import unresolved_value_classes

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
    operational = proposal.document_fields.get("operational_dependencies", {})
    if isinstance(operational, dict):
        aliases = {"dns": ("dns", "name_resolution"),
                   "time_synchronisation": ("time_synchronisation", "time synchron", "time", "ntp"),
                   "identity": ("identity",), "monitoring": ("monitoring",),
                   "backup": ("backup",), "remote_access": ("remote_access", "remote"),
                   "enterprise_services": ("enterprise_services", "enterprise service", "enterprise")}
        for name, keys in aliases.items():
            if any(token in low for token in keys):
                value = next((operational[key] for key in keys if key in operational), None)
                if isinstance(value, dict): value = value.get("value", value.get("description"))
                if value not in (None, ""): return str(value)
                return "Not established in the Traction Scada CSA — confirm with the service owner"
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


def _table_with_header(document: Any, headers: tuple[str, ...]) -> Any:
    """Find a table by its first-row header, independent of table position."""
    expected = tuple(value.casefold().strip() for value in headers)
    for table in document.tables:
        if not table.rows:
            continue
        actual = tuple(cell.text.casefold().strip() for cell in table.rows[0].cells)
        if actual == expected:
            return table
    return None


def _replace_table_rows(table: Any, rows: list[tuple[str, ...]]) -> None:
    prototype = copy.deepcopy(table.rows[1]._tr) if len(table.rows) > 1 else None
    for row in list(table.rows[1:]):
        table._tbl.remove(row._tr)
    for values in rows:
        row = copy.deepcopy(prototype) if prototype is not None else table.add_row()._tr
        if prototype is not None:
            table._tbl.append(row)
        cells = table.rows[-1].cells
        for cell, value in zip(cells, values):
            cell.text = str(value) if value not in (None, "") else "TBC"


def _populate_roadmap_table(document: Any, proposal: ScopeProposal) -> None:
    table = _table_with_header(document, ("Phase", "Objective", "Key Focus Areas", "Business Outcome"))
    if table is None:
        return
    phases = (
        ("Phase 1", "Phase 1 – Operational Readiness"),
        ("Phase 2", "Phase 2 – Segregation Recommendations"),
        ("Phase 3", "Phase 3 – Platform Resilience and Operational Maturity"),
    )
    existing = {row.cells[0].text: row for row in table.rows[1:]}
    rows = []
    for key, label in phases:
        items = [item for item in proposal.items
                 if (item.item_id.upper().startswith("UR1") and key == "Phase 1")
                 or (item.item_id.upper().startswith("SR") and key == "Phase 2")
                 or (item.item_id.upper().startswith("UR3") and key == "Phase 3")]
        focus = " / ".join(f"{item.title} ({item.item_id})" for item in items) or "TBC"
        source = existing.get(label)
        objective = source.cells[1].text if source is not None else "TBC"
        outcome = source.cells[3].text if source is not None else "TBC"
        rows.append((label, objective, focus, outcome))
    _replace_table_rows(table, rows)


def _populate_catalogue_table(document: Any, proposal: ScopeProposal) -> None:
    table = _table_with_header(document, ("SR", "Title", "Applicability", "Host Groups",
                                          "Bundled With", "Effort", "Operating Team"))
    if table is None:
        return
    rows = []
    for item in proposal.items:
        applicability = item.applicability
        if item.reason:
            applicability = f"{applicability}: {item.reason}"
        host_groups = ", ".join(item.host_groups)
        if not host_groups and item.applicability.casefold().startswith("decision required"):
            host_groups = "Decision required: confirm CSA host groups"
        rows.append((item.item_id, item.title, applicability,
                     host_groups, ", ".join(item.depends_on) or "None",
                     item.effort, ", ".join(item.stakeholders)))
    _replace_table_rows(table, rows)


def _populate_open_items_table(document: Any, proposal: ScopeProposal) -> None:
    table = _table_with_header(document, ("ID", "Question", "Affects", "Raised By", "Owner", "Status"))
    if table is None:
        return
    rows = []
    for index, item in enumerate(proposal.open_items, start=1):
        refs = ", ".join(ref.label for ref in item.source_refs) or "Project input"
        rows.append((f"OI-{index:02d}", item.question, "See catalogue / section", refs,
                     item.owner, item.status))
    _replace_table_rows(table, rows)


def _populate_appendix_table(document: Any, proposal: ScopeProposal) -> None:
    table = _table_with_header(document, ("SEP ID", "CSA Domain", "CSA Rating", "Typical Item",
                                          "Addressed By / Not Addressed: Reason"))
    if table is None:
        return
    rows = []
    traceability = proposal.traceability
    if not traceability:
        traceability = [{"sep_id": sep_id, "item_id": item.item_id}
                        for item in proposal.items for sep_id in item.sep_ids]
    for value in traceability:
        item_ids = value.get("item_ids", value.get("item_id", ""))
        if isinstance(item_ids, (list, tuple)):
            item_ids = ", ".join(str(item) for item in item_ids)
        addressed = value.get("addressed_by", value.get("addresses", item_ids))
        if isinstance(addressed, (list, tuple)):
            addressed = ", ".join(str(item) for item in addressed)
        rows.append((value.get("sep_id", value.get("id", "")),
                     value.get("csa_domain", value.get("domain", "")),
                     value.get("csa_rating", value.get("rating", "")),
                     value.get("typical_item", item_ids), addressed))
    _replace_table_rows(table, rows)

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
        def catalogue_ids(match: re.Match[str]) -> str:
            return ", ".join(token.strip() for token in match.group(1).split(","))
        value = re.sub(r"\[((?:UR|SR)\d+(?:\.\d+)?(?:\s*,\s*(?:UR|SR)\d+(?:\.\d+)?)+)\]",
                       catalogue_ids, value)
        value = re.sub(r"\[((?:UR|SR)\d+(?:\.\d+)?)\]", r"\1", value)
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
                     *, confirm_overwrite: bool = False, issued: bool = False) -> Path:
    if proposal.state not in {LifecycleState.READY_TO_BUILD, LifecycleState.DRAFT_READY}:
        raise ValueError(f"proposal is not ready to build: {proposal.state.value}")
    unresolved = unresolved_value_classes(proposal)
    if issued and unresolved["csa_not_established"]:
        fields = ", ".join(entry["field"] for entry in unresolved["csa_not_established"])
        raise ValueError(f"required CSA-derived mappings are unresolved: {fields}")
    template = Path(template_path).resolve(); output = Path(output_path).resolve()
    manifest = build_template_manifest(template)
    if proposal.template_hash != manifest.template_hash: raise ValueError("stale template manifest")
    if output.exists() and not confirm_overwrite: raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix="scope-", suffix=".docx", dir=output.parent, delete=False) as temp:
        scratch = Path(temp.name)
    try:
        shutil.copy2(template, scratch)
        host_count = sum(len(group.hosts) for group in proposal.host_groups)
        sites = ", ".join(sorted({group.site for group in proposal.host_groups if group.site}))
        explicit_host_count = proposal.document_fields.get("host_count")
        explicit_sites = proposal.document_fields.get("sites")
        fields = {"[System Name]": proposal.system_name, "[ System   Name ]": proposal.system_name,
                  "[UAT / PRD]": proposal.environment, "[ UAT / PRD ]": proposal.environment,
                  "[n]": str(explicit_host_count if explicit_host_count not in (None, "") else host_count or "TBC"),
                  "[sites]": str(explicit_sites if explicit_sites not in (None, "") else sites or "TBC")}
        fields.update({f"[{k}]": str(v) for k, v in proposal.document_fields.items()})
        for project_input in proposal.project_inputs:
            value = "TBC" if project_input.value in (None, "") else str(project_input.value)
            fields.setdefault(f"[{project_input.field_name}]", value)
            fields.setdefault(f"[{project_input.field_name.replace('_', ' ')}]", value)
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
        # The template uses bracketed UR/SR identifiers in fixed explanatory
        # text (including comma-separated lists). These are catalogue labels,
        # not unresolved customer inputs, so preserve the identifiers as text
        # in a reviewable draft.
        for placeholder in {field.placeholder for field in manifest.fields}:
            inner = placeholder[1:-1].strip() if placeholder.startswith("[") and placeholder.endswith("]") else ""
            tokens = [token.strip() for token in inner.split(",")]
            if tokens and all(re.fullmatch(r"(?:UR|SR)\d+(?:\.\d+)?", token) for token in tokens):
                fields[placeholder] = ", ".join(tokens)
        _replace_in_docx(scratch, fields)
        document = __import__('docx').Document(scratch)
        _populate_host_group_table(document, proposal)
        _populate_roadmap_table(document, proposal)
        _populate_catalogue_table(document, proposal)
        _populate_open_items_table(document, proposal)
        _populate_appendix_table(document, proposal)
        document.save(scratch)
        # Table population can restore fixed catalogue-ID placeholders from
        # prototype rows; run the same deterministic replacement pass once
        # after table materialisation as well.
        _replace_in_docx(scratch, fields)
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

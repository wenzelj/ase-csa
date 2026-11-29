"""Read-only inspection of the Change Scope DOCX template."""

from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path
from xml.etree import ElementTree as ET

from .contract import FieldCategory, SourceClass, TemplateField


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}
GUIDANCE = re.compile(r"\[GUIDANCE:.*?\]", re.S)
ITEM_ID = re.compile(r"\b(?:UR|SR)\d+(?:\.\d+)?\b")
PLACEHOLDER = re.compile(r"\[[^\]]+\]")


@dataclass(frozen=True)
class TemplateBlock:
    ordinal: int
    kind: str
    text: str
    anchor: str
    guidance: bool = False
    placeholders: tuple[str, ...] = ()
    item_ids: tuple[str, ...] = ()
    section_anchor: str = ""
    fields: tuple["TemplateField", ...] = ()

    def to_dict(self) -> dict:
        value = asdict(self)
        value["fields"] = [field.to_dict() for field in self.fields]
        return value


@dataclass(frozen=True)
class TemplateManifest:
    path: str
    template_hash: str
    blocks: tuple[TemplateBlock, ...]
    fields: tuple["TemplateField", ...] = ()
    diagnostics: tuple[dict, ...] = ()

    @property
    def headings(self) -> tuple[TemplateBlock, ...]:
        return tuple(block for block in self.blocks if block.kind == "heading")

    @property
    def item_ids(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(item for block in self.blocks for item in block.item_ids))

    def lookup(self, item_or_text: str) -> tuple[TemplateBlock, ...]:
        needle = item_or_text.casefold()
        return tuple(block for block in self.blocks if needle in block.text.casefold()
                     or item_or_text in block.item_ids)

    def unresolved(self, text: str | None = None) -> list[str]:
        values = text if text is not None else "\n".join(block.text for block in self.blocks)
        return sorted(set(PLACEHOLDER.findall(values)))

    def guidance_blocks(self) -> tuple[TemplateBlock, ...]:
        return tuple(block for block in self.blocks if block.guidance)

    def output_fields(self) -> tuple["TemplateField", ...]:
        return tuple(field for field in self.fields if field.output)

    def unsupported_fields(self) -> tuple["TemplateField", ...]:
        return tuple(field for field in self.fields if field.category == FieldCategory.UNSUPPORTED)

    def to_dict(self) -> dict:
        return {"path": self.path, "template_hash": self.template_hash,
                "blocks": [block.to_dict() for block in self.blocks],
                "fields": [field.to_dict() for field in self.fields],
                "diagnostics": list(self.diagnostics)}


def _hash(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _text(element: ET.Element) -> str:
    return " ".join((node.text or "") for node in element.findall(".//w:t", NS)).strip()


def _anchor(kind: str, ordinal: int, text: str, template_hash: str, occurrence: int = 1) -> str:
    del ordinal  # The visible ordinal is retained on the block, not used as its identity.
    digest = hashlib.sha256(f"{template_hash}:{kind}:{text}".encode("utf-8")).hexdigest()[:12]
    suffix = f"~{occurrence}" if occurrence > 1 else ""
    return f"{kind}#{digest}{suffix}"


def _category(section: str, text: str, item_ids: tuple[str, ...]) -> str:
    value = f"{section} {text}".casefold()
    if "appendix a" in value or "sep id" in value or "csa rating" in value:
        return FieldCategory.SEP_TRACEABILITY
    if "open items" in value or "question?" in value:
        return FieldCategory.OPEN_ITEM
    if item_ids or any(token in value for token in ("phase 1", "phase 2", "phase 3", "roadmap", "uplift")):
        return FieldCategory.CATALOGUE
    if "host group" in value or "hostname" in value or "device type" in value:
        return FieldCategory.HOST_GROUP
    if any(token in value for token in ("dependency", "interdepend", "supporting capabilities", "support teams",
                                       "scope and assumptions", "consequence of no change")):
        return FieldCategory.DEPENDENCY
    if any(token in value for token in ("summary", "platform summary", "host count")):
        return FieldCategory.SUMMARY
    if any(token in value for token in ("document", "version", "prepared", "approv", "distribution", "confidential")):
        return FieldCategory.DOCUMENT_CONTROL
    return FieldCategory.UNSUPPORTED


def _source_class(category: str, placeholder: str) -> str:
    value = placeholder.casefold()
    if "system" in value or "uat / prd" in value or "prd / uat" in value:
        return SourceClass.PROJECT_INPUT
    if any(token in value for token in ("decision required", "applies", "n/a", "item ids", "effort", "~n h",
                                        "team", "reason", "option", "question", "open / closed", "addressed")):
        return SourceClass.DECISION_REQUIRED
    if category in {FieldCategory.SUMMARY, FieldCategory.HOST_GROUP, FieldCategory.SEP_TRACEABILITY}:
        return SourceClass.CSA_DERIVED
    if category == FieldCategory.CATALOGUE:
        return SourceClass.DECISION_REQUIRED
    if category == FieldCategory.DEPENDENCY:
        return SourceClass.CSA_DERIVED
    if category == FieldCategory.DOCUMENT_CONTROL:
        return SourceClass.PROJECT_INPUT
    return SourceClass.PROJECT_INPUT


def _validation_rule(category: str, placeholder: str) -> str:
    value = placeholder.casefold()
    if "uat / prd" in value or "prd / uat" in value:
        return "one-of: UAT, PRD"
    if "dd/mm/yyyy" in value:
        return "date: DD/MM/YYYY"
    if "yes / no" in value:
        return "one-of: Yes, No"
    if "met / not met / partial / gap" in value:
        return "one-of: Met, Not Met, Partial, Gap"
    if "question" in value:
        return "question"
    if category == FieldCategory.HOST_GROUP:
        return "host-group-reference"
    if category == FieldCategory.SEP_TRACEABILITY:
        return "sep-traceability"
    if category == FieldCategory.UNSUPPORTED:
        return "unsupported-template-field"
    return "non-empty"


def _field(placeholder: str, block: TemplateBlock, section_anchor: str, section_category: str,
           occurrence: int) -> TemplateField:
    category = _category(section_category, block.text, block.item_ids)
    if category == FieldCategory.UNSUPPORTED and section_category != FieldCategory.UNSUPPORTED:
        category = section_category
    guidance = block.guidance
    return TemplateField(placeholder, category, section_anchor, _source_class(category, placeholder),
                         required=not guidance and "tbc" not in placeholder.casefold(),
                         validation_rule=_validation_rule(category, placeholder), block_anchor=block.anchor,
                         occurrence=occurrence, output=not guidance)


def build_template_manifest(path: str | Path) -> TemplateManifest:
    source = Path(path).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".docx":
        raise FileNotFoundError(source)
    with zipfile.ZipFile(source) as package:
        root = ET.fromstring(package.read("word/document.xml"))
    template_hash = _hash(source)
    blocks: list[TemplateBlock] = []
    fields: list[TemplateField] = []
    diagnostics: list[dict] = []
    ordinal = 0
    anchor_counts: dict[tuple[str, str], int] = {}
    section_anchor = "document-control"
    section_category = FieldCategory.DOCUMENT_CONTROL
    body = root.find("./w:body", NS)
    if body is None:
        return TemplateManifest(str(source), template_hash, (), (), ())
    for element in body:
        if element.tag == f"{{{W}}}p":
            paragraph = element
            kind = "paragraph"
        elif element.tag == f"{{{W}}}tbl":
            paragraph = element
            kind = "table"
        else:
            continue
        ordinal += 1
        value = _text(paragraph)
        if not value:
            continue
        style = paragraph.find("./w:pPr/w:pStyle", NS) if kind == "paragraph" else None
        style_id = style.attrib.get(f"{{{W}}}val", "") if style is not None else ""
        if kind == "paragraph" and style_id.lower().startswith("heading"):
            kind = "heading"
            section_anchor = _anchor("S", ordinal, value, template_hash)
            section_category = _category(value, value, tuple(dict.fromkeys(ITEM_ID.findall(value))))
        guidance = bool(GUIDANCE.search(value))
        if kind == "table":
            value = " | ".join(_text(cell) for cell in paragraph.findall(".//w:tc", NS)).strip(" |")
            if not value:
                continue
        key = (kind[0].upper(), value)
        occurrence = anchor_counts.get(key, 0) + 1
        anchor_counts[key] = occurrence
        block = TemplateBlock(ordinal, kind, value, _anchor(kind[0].upper(), ordinal, value, template_hash, occurrence),
                              guidance, tuple(PLACEHOLDER.findall(value)), tuple(dict.fromkeys(ITEM_ID.findall(value))),
                              section_anchor)
        block_fields = tuple(_field(item, block, section_anchor, section_category, index)
                             for index, item in enumerate(block.placeholders, start=1))
        block = TemplateBlock(block.ordinal, block.kind, block.text, block.anchor, block.guidance,
                              block.placeholders, block.item_ids, block.section_anchor, block_fields)
        blocks.append(block)
        fields.extend(block_fields)
        for field in block_fields:
            if field.category == FieldCategory.UNSUPPORTED:
                diagnostics.append({"code": "UNSUPPORTED_TEMPLATE_PLACEHOLDER", "placeholder": field.placeholder,
                                    "block_anchor": field.block_anchor, "section_anchor": field.section_anchor,
                                    "output": field.output})
    return TemplateManifest(str(source), template_hash, tuple(blocks), tuple(fields), tuple(diagnostics))


def scan_output(text: str) -> dict[str, list[str]]:
    guidance = GUIDANCE.findall(text)
    remaining = GUIDANCE.sub("", text)
    return {"guidance": guidance, "placeholders": sorted(set(PLACEHOLDER.findall(remaining)))}

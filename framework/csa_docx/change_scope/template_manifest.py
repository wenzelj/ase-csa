"""Read-only inspection of the Change Scope DOCX template."""

from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass, asdict
from pathlib import Path
from xml.etree import ElementTree as ET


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

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class TemplateManifest:
    path: str
    template_hash: str
    blocks: tuple[TemplateBlock, ...]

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

    def to_dict(self) -> dict:
        return {"path": self.path, "template_hash": self.template_hash,
                "blocks": [block.to_dict() for block in self.blocks]}


def _hash(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _text(element: ET.Element) -> str:
    return " ".join((node.text or "") for node in element.findall(".//w:t", NS)).strip()


def _anchor(kind: str, ordinal: int, text: str) -> str:
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:4]
    return f"{kind}{ordinal}#{digest}"


def build_template_manifest(path: str | Path) -> TemplateManifest:
    source = Path(path).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".docx":
        raise FileNotFoundError(source)
    with zipfile.ZipFile(source) as package:
        root = ET.fromstring(package.read("word/document.xml"))
    blocks: list[TemplateBlock] = []
    ordinal = 0
    for paragraph in root.findall(".//w:body/w:p", NS):
        ordinal += 1
        value = _text(paragraph)
        if not value:
            continue
        style = paragraph.find("./w:pPr/w:pStyle", NS)
        style_id = style.attrib.get(f"{{{W}}}val", "") if style is not None else ""
        kind = "heading" if style_id.lower().startswith("heading") else "paragraph"
        guidance = bool(GUIDANCE.search(value))
        blocks.append(TemplateBlock(ordinal, kind, value, _anchor("P", ordinal, value), guidance,
                                    tuple(PLACEHOLDER.findall(value)), tuple(dict.fromkeys(ITEM_ID.findall(value)))))
    for ordinal, table in enumerate(root.findall(".//w:body/w:tbl", NS), start=1):
        value = " | ".join(_text(cell) for cell in table.findall(".//w:tc", NS)).strip(" |")
        if not value:
            continue
        guidance = bool(GUIDANCE.search(value))
        blocks.append(TemplateBlock(ordinal, "table", value, _anchor("T", ordinal, value), guidance,
                                    tuple(PLACEHOLDER.findall(value)), tuple(dict.fromkeys(ITEM_ID.findall(value)))))
    return TemplateManifest(str(source), _hash(source), tuple(blocks))


def scan_output(text: str) -> dict[str, list[str]]:
    guidance = GUIDANCE.findall(text)
    remaining = GUIDANCE.sub("", text)
    return {"guidance": guidance, "placeholders": sorted(set(PLACEHOLDER.findall(remaining)))}

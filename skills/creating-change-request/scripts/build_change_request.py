#!/usr/bin/env python3
"""
build_change_request.py

Stamp a set of field values into a Change Request .docx that uses the
two-column "Field | Data" table format (see creating-change-request/SKILL.md).

This script does NOT read a runbook or decide what the content should say --
that judgement call (what goes in Primary CI, what the Risk narrative says,
etc.) is the skill's job, done by a person or by an agent reading the runbook.
This script only takes the already-decided field values and writes them into
a copy of a template .docx, preserving that template's existing formatting
(bold headings, bullet-list styling) by cloning its own paragraphs rather
than inventing new styles.

Usage:
    python3 build_change_request.py \\
        --template "Change 4 - Mackay UTC DTC migration v1.docx" \\
        --output   "Change 6 - Example migration v1.docx" \\
        --values   values.json

values.json shape (see example-values.json in this folder):
{
  "title": "...",
  "description": [
    ["High-level objective", "..."],
    ["Implementation plan", "..."],
    ["1. Business reasons", "..."],
    ["2. Systems and business operations impacted; communication and approval", "..."],
    ["3. Impact to Aurizon if the change fails or is deferred", "..."]
  ],
  "change type": "Normal - Minor",
  "requestor": "...",
  "change owner": "...",
  "primary ci": "...",
  "additional cis": ["...", "...", "..."],
  "proposed start date/time": "...",
  "proposed end date/time": "...",
  "outage start date/time": "...",
  "outage end date/time": "...",
  "risk": "...",
  "attachments": ["...", "..."]
}

Keys are matched against the template's own "Field" column labels,
case-insensitively and ignoring punctuation/spacing, so this works with any
template that uses the same Field/Data table shape even if the field order
or exact label spelling (e.g. "Additional CIs" vs "Additional Cis") differs.
A key with no matching row is reported and skipped; a template row with no
matching key is left untouched.
"""

import argparse
import copy
import json
import re
import sys

import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

# Fields that are rendered as a bulleted list (one list item per entry).
BULLET_FIELDS = {"additional cis", "attachments"}
# The field that gets the heading/body/blank-spacer "Description" treatment.
DESCRIPTION_FIELDS = {"description"}
# Everything else is treated as a single free-text paragraph.


def normalise(label):
    return re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()


def clear_runs_keep_first(paragraph):
    runs = paragraph.runs
    if not runs:
        return None
    first = runs[0]
    for r in runs[1:]:
        r._r.getparent().remove(r._r)
    return first


def set_single_paragraph(cell, text):
    paragraphs = cell.paragraphs
    p = paragraphs[0]
    for extra in paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    first = clear_runs_keep_first(p)
    if first is None:
        first = p.add_run()
    first.text = text
    first.bold = False


def set_bullet_list(cell, items):
    """Clone the cell's own first bullet paragraph as a template so the
    existing list numbering/style (numId, pStyle) is reused exactly."""
    template = copy.deepcopy(cell.paragraphs[0]._p)
    tc = cell._tc
    for p in list(cell.paragraphs):
        p._p.getparent().remove(p._p)
    for item in items:
        newp = copy.deepcopy(template)
        for r in newp.findall(qn("w:r")):
            newp.remove(r)
        r = OxmlElement("w:r")
        t = OxmlElement("w:t")
        t.set(qn("xml:space"), "preserve")
        t.text = item
        r.append(t)
        newp.append(r)
        tc.append(newp)


def set_description(cell, sections):
    """sections: list of [heading_or_null, body_text].
    Clones the cell's existing bold-heading paragraph, plain-body paragraph
    and blank-spacer paragraph as templates, so a template with a different
    number of sub-sections than the new content still renders correctly."""
    paras = list(cell.paragraphs)
    heading_tpl = body_tpl = blank_tpl = None
    for p in paras:
        if p.runs and p.runs[0].bold:
            heading_tpl = copy.deepcopy(p._p)
        elif p.runs:
            body_tpl = copy.deepcopy(p._p)
        else:
            blank_tpl = copy.deepcopy(p._p)
    if heading_tpl is None or body_tpl is None:
        raise ValueError(
            "Could not find both a bold heading paragraph and a body "
            "paragraph in the template's Description cell to clone from."
        )
    if blank_tpl is None:
        # Fall back to the body template with its text stripped.
        blank_tpl = copy.deepcopy(body_tpl)

    tc = cell._tc
    for p in paras:
        p._p.getparent().remove(p._p)

    def make_para(template, text):
        newp = copy.deepcopy(template)
        for r in newp.findall(qn("w:r")):
            newp.remove(r)
        if text is not None:
            r = OxmlElement("w:r")
            src_r = template.find(qn("w:r"))
            if src_r is not None:
                src_rpr = src_r.find(qn("w:rPr"))
                if src_rpr is not None:
                    r.append(copy.deepcopy(src_rpr))
            t = OxmlElement("w:t")
            t.set(qn("xml:space"), "preserve")
            t.text = text
            r.append(t)
            newp.append(r)
        return newp

    for idx, (heading, body) in enumerate(sections):
        if heading:
            tc.append(make_para(heading_tpl, heading))
        tc.append(make_para(body_tpl, body))
        if idx != len(sections) - 1:
            tc.append(copy.deepcopy(blank_tpl))


def build(template_path, output_path, values):
    d = docx.Document(template_path)
    if not d.tables:
        raise ValueError("Template has no table; expected a Field/Data table.")
    table = d.tables[0]

    normalised_values = {normalise(k): v for k, v in values.items()}
    applied, unmatched_values = set(), set(normalised_values)

    for row in table.rows:
        label = row.cells[0].text.strip()
        key = normalise(label)
        if key not in normalised_values or key == "field":
            continue
        value = normalised_values[key]
        data_cell = row.cells[1]
        if key in DESCRIPTION_FIELDS:
            set_description(data_cell, value)
        elif key in BULLET_FIELDS:
            set_bullet_list(data_cell, value)
        else:
            set_single_paragraph(data_cell, value)
        applied.add(key)
        unmatched_values.discard(key)

    d.save(output_path)
    return applied, unmatched_values


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--template", required=True, help="Path to an existing Change Request .docx to use as the format template")
    ap.add_argument("--output", required=True, help="Path to write the new Change Request .docx to")
    ap.add_argument("--values", required=True, help="Path to a JSON file of field values (see this script's docstring)")
    args = ap.parse_args()

    with open(args.values, "r", encoding="utf-8") as f:
        values = json.load(f)

    applied, unmatched = build(args.template, args.output, values)

    print(f"Wrote {args.output}")
    print(f"Applied fields: {sorted(applied)}")
    if unmatched:
        print(f"WARNING - no matching row in the template for: {sorted(unmatched)}", file=sys.stderr)


if __name__ == "__main__":
    main()

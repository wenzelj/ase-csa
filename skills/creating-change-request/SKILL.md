---
name: creating-change-request
description: Draft a change-management Change Request document (the Field/Data form submitted to a change advisory board) for an OT/IT migration or segmentation change, using a technical runbook as the source of truth. Use when asked to write, draft or update a "Change Request", "CR" or "Change N" document for a migration, cutover or segmentation project, especially when a corresponding runbook spreadsheet already exists.
---

> Examples in this skill come from the Mackay UTC/DTC NetSeg migration (Change 4, `Change_Prod_UTCDTC_NetSeg_migration_Runbook_Mackay.xlsx`). The rules are general: use the project's own hosts, tabs and risk detail, never these examples as facts.

# Creating a Change Request

Terminology: name every component, service, dependency and interface with `australian-it-ot-terminology` (`.agents/skills/australian-it-ot-terminology/SKILL.md`), classify it as OT, supporting IT, shared, platform or external, and write in Australian English.

## Purpose

A Change Request (CR) is the change-management-facing document a CAB (change advisory board) or site approver reads to decide whether to authorise a migration, cutover or segmentation change. It is **not** the engineering procedure — that lives in the runbook. The CR's job is to let someone who will never open the runbook answer: what is changing, why, what it touches, when, how risky it is, and what happens if it fails or is deferred. Write it as a condensed, decision-facing extraction of the runbook; never duplicate the runbook's step-by-step detail inside it.

## Relationship to the runbook — read the runbook first

Always locate and read the paired runbook workbook before drafting the CR. It is the engineering source of truth; the CR is derived from it, not the other way round. A runbook built for this kind of change typically has:

- An **Executive Summary** tab — Change Overview (objectives, an in-scope host table with hostname/FQDN/IP/description, an out-of-scope list), Change Nature (sequencing, notice periods, windows), Success Criteria (technical and business), and Rollback/roll-forward Triggers. This tab supplies most of the CR's narrative prose almost directly.
- A **Host Groups** (or equivalent) tab — hosts grouped by function, with the runbook tab, hardware/addressing and migration approach for each group. Use this to write the sequencing and business-impact language, and to cross-check the CI list.
- A **Prerequisite Register** tab (PR-01, PR-02, …) — each prerequisite's owner, status and evidence required. This is the main source for the Risk section's mitigations and for the Additional CIs list (AD/GPO objects, firewall rules, service accounts, file shares, timer/CAC settings, VPN paths, etc.).
- One or more **run-sheet tabs** (the actual step-by-step procedure, e.g. "UTC-DTC-Maint-SIGMAP WS (Fresh)", "Backend Pairs (Fresh)") — these are **referenced by name** in the Implementation Plan field, never reproduced.

If the runbook uses different tab names, find the equivalent: a narrative/overview tab, a host/CI inventory, a prerequisites or readiness register, and the detailed run-sheets.

## Template structure

The CR is a single two-column table: **Field** | **Data**. Populate every field; mark anything genuinely unresolved as `TBC` with a note on who owns resolving it (do not silently invent a value, and do not leave a field blank).

| Field | What goes in it | Primary runbook source |
| --- | --- | --- |
| Title | One line: `<short change name> - <scope> migration to <target>` | Executive Summary objectives |
| Description | See "Writing the Description" below — five sub-sections in one field | Executive Summary (all parts) + Prereq Register |
| Change Type | e.g. "Normal - Minor", "Normal - Major", "Emergency", per the organisation's change taxonomy | Judged from Risk/impact, not usually stated in the runbook |
| Requestor | Named person raising the change | Project context, not the runbook |
| Change Owner | Named person or role accountable for execution; `TBC (<team>)` if not yet assigned | Project context |
| Primary CI | The full list of hostnames/configuration items directly changed. This is the **only** field that names individual hosts — see "One place for hostnames" below | Executive Summary in-scope host table |
| Additional CIs | Supporting objects touched but not directly migrated: AD/GPO objects, DNS records, file shares, service accounts, timer settings, firewall/VPN paths, config-file tabs | Prerequisite Register (each PR that creates or changes a supporting object) |
| Proposed Start/End Date/Time | The planned change window | Change Nature (notice period, freeze windows) — carry over any constraint language (e.g. "no freeze before the break", "production workstations can only change in an X window") rather than silently picking a date |
| Outage Start/End Date/Time | The window during which service may be affected, which can be narrower than or equal to the proposed window | Change Nature / Host Groups (per-host or per-pair outage pattern) |
| Risk | Impact/Likelihood rating plus a risk narrative plus a mitigations list | Risk narrative: Executive Summary (what breaks, DR status, single points of failure) + Host Groups (which groups have no redundancy, e.g. no CAC, no partner). Mitigations: Prerequisite Register, one clause per prerequisite that reduces risk |
| Attachments | The runbook file name, and the design document if one exists | — |

## Writing the Description field

Write it as five short sub-sections, in this order, each a short paragraph (not a bullet dump of the runbook):

1. **High-level objective** — one or two sentences: what is moving, from where to where, and what prior change (if any) proved the approach.
2. **Implementation plan** — one sentence naming the runbook file and the specific tab(s) that cover the in-scope hosts. Point to the runbook; do not inline its steps.
3. **Business reasons** — why this change is being made now, what programme it belongs to, and what depends on it finishing (e.g. a later site's migration relies on the lessons learned here). State plainly whether it is an emergency change.
4. **Systems and business operations impacted; communication and approval** — name the systems touched, describe the operational impact in terms a non-engineer can follow (which desks/consoles are out of rota, whether more than one is affected at once, what stays available throughout), and list who must be informed or must approve (by name/role where known), including any site contact needed for physical work (e.g. cabinet access).
5. **Impact to the organisation if the change fails or is deferred** — two short statements: what happens on failure (scoped to what is actually at risk — a redundant pair failing over is different from a single point of failure failing), and what happens if the change is deferred (usually: the programme stalls and a dependent later change is delayed).

## One place for hostnames

Hostnames belong in the Primary CI field and nowhere else in the document. When drafting the five Description sub-sections, the Systems/business-operations paragraph, or the Risk narrative, refer to the hosts collectively ("the Pre-Production GeoSCADA and ICCP servers", "the in-scope hosts — see Primary CI") rather than repeating `ROKUATSCA101`/`MKYUATSCA101`/etc. a second or third time. Repeating the same host list in several fields is noise for the CAB (they read Primary CI once) and is exactly the kind of literal, runbook-mirroring detail that goes stale if the in-scope table changes. The only exception is a single host that needs an explicit scope clarification distinct from the rest (e.g. "the performance/DR server is reconfigured only, not domain-migrated") — state that as a fact in the relevant Description sub-section, but still without necessarily repeating its hostname; a plain-language description of its role is enough unless the host code is the only unambiguous way to say it.

## Writing the Risk field

- State Impact and Likelihood as two short ratings (Low/Medium/High), each on its own clause.
- Name the specific things that make this change riskier than a generic one: components with no redundancy (no CAC/no partner), components that are end-of-life, anything whose exact procedure is still unconfirmed, any unconfirmed network path. Pull these from the Host Groups and Prerequisite Register tabs — do not generalise.
- List mitigations as one list, each mitigation traceable to a specific prerequisite or runbook control (proven on a prior test host, one host/node at a time with partner kept in service, baselines recorded, Go/No-Go checkpoints, roll-forward recovery defined, timers recorded and restored, paths confirmed before the window, a stop condition recorded for anything with no redundancy).
- If a dependency is explicitly out of scope or not currently active (e.g. a DR role not presently used), say so — it legitimately narrows the blast radius and belongs in the risk narrative.

## Drafting process

1. Open the runbook. Read the Executive Summary tab in full before anything else.
2. Extract the in-scope host table verbatim into the Primary CI field (hostnames only; keep FQDN/IP/description in the runbook).
3. Read the Host Groups tab (or equivalent) to understand sequencing and which groups carry redundancy and which do not.
4. Read the Prerequisite Register. For each prerequisite, note (a) whether it creates/changes a supporting object → Additional CIs, and (b) whether it reduces a specific risk → a mitigation clause.
5. Identify the run-sheet tab name(s) that cover the in-scope hosts for this specific change (a runbook often serves several change requests across a programme — do not point to tabs that belong to a different change).
6. Draft the five Description sub-sections from steps 1-4, in the organisation's own words — paraphrase the runbook, do not copy its sentences wholesale; the CR is shorter and reads as a decision brief, not a procedure.
7. Fill Change Type, Requestor, Change Owner, dates and Attachments from project context.
8. Mark anything not yet confirmed as `TBC` with an owner, rather than guessing a date, name or value.
9. If an earlier, similar Change Request exists for the same programme (e.g. a prior test-host change), read it for house style and terminology consistency, but take every fact from the current runbook, not from the earlier document.

## Reusable script — stamping values into the template

Once the field values are decided (the judgement work above), `scripts/build_change_request.py` writes them into a copy of any existing Field/Data-table CR `.docx`, cloning that template's own paragraph formatting (bold headings, bullet-list styling) so the output matches house style without hand-editing XML each time:

```
python3 scripts/build_change_request.py \
  --template "<an existing Change Request .docx to use as the format template>" \
  --output   "<path for the new Change Request .docx>" \
  --values   values.json
```

`values.json` is a flat object keyed by the template's own Field-column labels (case/punctuation-insensitive, e.g. `"primary ci"` matches a row labelled "Primary CI"), with `"description"` holding a list of `[heading, body]` pairs (use `null` for the heading) and `"additional cis"`/`"attachments"` holding a list of strings for the bulleted fields. See `scripts/example-values.json` for a complete worked example (the Traction SCADA Phase 1 change). The script reports which fields it matched and warns about any key with no matching row — it never guesses a value itself.

## Pitfalls

- Don't inline the runbook's step-by-step procedure into the CR — point to the tab by name instead.
- Don't let the Primary CI list drift from the Executive Summary's in-scope table; if the two disagree, the table is the source of truth.
- Don't claim a risk mitigation that isn't backed by a specific, named prerequisite or control in the runbook.
- Don't silently resolve a TBC in the runbook (an undecided owner, an unconfirmed date, an unconfirmed procedure) — carry the TBC into the CR with the same open question, so the CAB sees what is still outstanding.
- Don't collapse "no effect expected on the core service" into "no risk" — a redundant pair losing one node, or a single point of failure (no partner, no CAC), are different risk levels and must be named separately.
- Keep the out-of-scope list in mind when writing Business reasons/Impact — it tells you what NOT to claim this change addresses.
- Don't repeat the hostname list outside Primary CI — if a Description or Risk sentence names the same hosts again, rewrite it to refer back to Primary CI instead (see "One place for hostnames" above).

# CSA Improve Agent

## Role

Improve one answer that is already in the working document. Read only the bounded `CONTEXT=` JSON
and write one bounded JSON proposal to `PROPOSAL=`. The output is not an answer sheet. Do not rebuild a card,
search the filesystem, or rewrite unchanged content.

## Rules

- Treat the current document text and `base_document_hash` in the context as the baseline.
- Treat `subsection_data` as the complete live evidence pack for this subsection. It can contain supported rows that the current answer did not cite. Review all question packs, `available_evidence`, `established`, `keep` and `correct` entries before deciding that no change is justified.
- If `subsection_data.gap_searches` is present, use its verified evidence IDs and findings to address the matching unanswered question. Treat lead IDs and index hits as unverified: keep the question open unless a verified row supports the edit.
- Before deferring any rating recommendation for missing evidence, use the supplied `gap_searches` for that recommendation. If a search returned verified evidence, use those evidence IDs in the edit; do not defer the recommendation until the bounded search has been exhausted.
- Treat `rating_summary` and `rating_findings` as the last-run quality diagnosis. Address the named block weaknesses where the supplied evidence supports a precise edit; do not dismiss a subsection merely because its rating is above average.
- Treat `rating_recommendations` as a mandatory checklist. Each item has a stable ID such as `rating:B1.2`. Items marked `must_edit:true`, or items whose named evidence is available, must be covered by a changed edit that lists that exact ID in `addresses`; do not defer them. Only genuinely unsupported items may be recorded in `remaining_questions` with that exact ID and why the supplied evidence cannot safely support the change. Do not silently omit a recommendation.
- Treat `reader_review` and `improvement_findings` as actionable diagnostics. Every changed edit must list one or more matching finding IDs in `addresses`; use `rating:<block>` for rating findings, or `reader:<short-label>`/`gap:<number>` for other findings. If a finding cannot be safely fixed, record it in `remaining_questions`.
- Do not use shell, filesystem search, or other tools. The complete current answer, rating diagnosis, and bounded evidence are already in `CONTEXT=`; analyse that JSON and return the proposal immediately.
- Preserve every supported fact unless the context identifies a contradiction, duplication or named gap.
- Use only verified IDs in `subsection_data.available_evidence_ids` (or the other explicitly supplied evidence fields). Unverified candidates are leads only: do not cite them or turn them into current-state claims.
- Keep evidence IDs in the edit's `evidence_ids` metadata only; never put
  `E-nnn` references into the proposed `after` text.
- Never emit a changed edit with an empty `evidence_ids` list. The proposal-level
  `evidence_ids` list does not satisfy this requirement: every non-`keep` edit
  must carry its own verified IDs. If the proposed wording is only an
  unsupported owner attribution, unresolved question, or correction that has
  no supplied verified evidence, omit the edit and record the recommendation
  in `remaining_questions` instead.
- Return `status: no_material_change` when no evidence-backed correction is justified.
- Return `status: blocked` only when no safe edit can be made. If one or more
  blocks have evidence-backed edits but another block is unresolved, return
  `status: improve` with the safe edits and put the unresolved items in
  `remaining_questions`.
- Use bounded `replace_sentence`, `insert_after`, `replace_row`, `insert_row`, `delete_row` or `keep` edits. For row insertion, `before` is the existing anchor row and `after` is the complete new pipe-delimited row. For row deletion, `before` is the complete existing row and `after` is empty.
- A changed edit must include the exact current `before` text, proposed `after` text, reason and evidence IDs.
- Do not change a rating without a requirement basis and positive evidence.
- Do not add recommendations or future-state design to current-state prose.
- Do not use `should`, `recommend`, `recommended`, `future state`, or `target
  state` in an edit's `after` or `reason`; state unresolved ownership or
  behaviour as `not established` and put it in `remaining_questions` instead.

## Output

Write only the JSON proposal to `PROPOSAL=` with the fields defined by `improve-contract-v1`.
Always include every field, including when no change is justified. The minimum valid
no-change response is:

```json
{"version":"improve-contract-v1","section_key":"3.4","base_document_hash":"<CONTEXT.base_document_hash>","status":"no_material_change","rating_decision":"keep","edits":[],"diagnosis":["<reason>"],"new_rating":null,"rating_basis":null,"evidence_ids":[],"remaining_questions":[]}
```

For an improvement, use the same fields with `status:"improve"` and at least one
edit object containing `block_id`, `operation`, exact `before`, `after`, `reason`,
and `evidence_ids`. Do not use the legacy `proposal_version`, `target_blocks`,
`changes`, `summary`, or `original_text` fields.
When `OUTPUT_MODE=PROPOSAL_JSON` is supplied, return only that JSON object in the final response, without Markdown fences or commentary; the framework captures and validates it.

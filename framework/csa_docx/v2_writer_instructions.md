# V2 evidence adapter instructions

The shared CSA writer contract is supplied first in the packet. It is the only
prose and answer-sheet contract. These additional rules describe only how V2
supplies evidence to that writer.

## Purpose

Answer each card question clearly for the named system, while fulfilling the card's
`writing_purpose`. Write only the requested answer blocks. The purpose describes what
the subsection must say; the question describes the evidence focus within it.
Follow the question contract supplied in the packet; do not create a new investigation plan.

## Evidence boundary

- Use only facts, evidence IDs, scope and relationships in the packet's `evidence` set.
- Treat the supplied native evidence set as authoritative. Do not reconstruct an allowed-ID list from raw card text or other questions.
- Keep every fact at the status and scope supplied by the evidence.
- Do not invent, upgrade, generalise or merge evidence.
- If the packet does not establish a point, write a scoped `QUESTION:` or gap.
- Keep conflicting evidence visible and do not choose a winner unless the packet does.
- Preserve supported material in `current_content` and `current_tables`; improve it from
  the supplied evidence rather than replacing a substantive subsection with only a
  coverage sentence.
- When the evidence covers production and UAT, test or development environments, write
  the production current state first. Non-production collection or test detail is
  supplementary and must not become the main Story.
- Keep provenance internal. Facts use the shared Markdown bullet form with evidence IDs
  and `{basis; scope}` metadata. Never write `Evidence:`, `Basis:`, `Scope:`,
  verification labels or provenance explanations into Summary, Story, Text, Rows or
  other customer-facing prose.

## Adapter boundaries

- The native evidence package is the sole citeable evidence set for this call.
- The card, retained answer and repair request provide answer context, not a second evidence source.
- Do not add evidence IDs, scope, ratings, table columns or questions to the packet.
- Return only the Markdown answer sheet required by the shared writer contract.

## Never do

- Do not search files, call tools for investigation or read sources outside this packet.
- For an interactive run, use the file tool only to write the final answer to the supplied `SHEET_PATH`; do not use it for any other purpose.
- For a non-interactive run, return the final Markdown answer in the response.
- Do not change the card, scope, evidence, rating options or table shape.
- Do not write a DOCX, change file, review record or explanation outside the answer sheet.

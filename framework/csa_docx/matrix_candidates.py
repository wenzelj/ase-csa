"""Evidence already in the matrix that may answer a question, found with the topic's own words.

A question is usually worded differently from the evidence that answers it: "which time connections were observed to
which servers" against "Time source on HOST: SERVER". Matching the question's words alone misses the row, and the
framework's own earlier "no evidence answers: ..." rows, which repeat the question word for word, outrank the real
evidence. This ranks the matrix's VERIFIED rows by the question's words and by the topic vocabulary (``look_for``: the
phrases the evidence for this topic uses), never offers a row the framework wrote about a gap, and returns the best few
for a person or the answer agent to read. It decides nothing: a candidate is a row to read, not an answer.
"""
from __future__ import annotations

import re

_WORD = re.compile(r"[A-Za-z][A-Za-z\-]{3,}")
_STOP = set("""which what where when whether does have this that with from into each every other their there about
observed seen shown connections connection hosts host servers server whole sits above any some than then them they
these those also could would should will been being were over under between across and the for are was not who how why
confirm confirmed owner owners network""".split())
#: rows that are the framework's own record of a gap, or a pointer to a question: never evidence
_SKIP_AREAS = {"discovery_required", "gap_lookup"}
#: the statuses the evidence matrix itself treats as able to answer a question (evidence_matrix.py ANSWER_STATUSES)
ANSWER_STATUSES = ("VERIFIED", "INFERRED")

# Evidence was recorded under several spellings before topic areas were
# standardised.  Keep this small and shared at the matcher boundary so old
# rows remain discoverable by every card, not only by one topic's pack code.
_AREA_ALIASES = [
    {"identity_and_authentication", "identity_authentication", "identity_and_access"},
    {"internet_and_smtp", "internet_access_communications"},
    {"asset_inventory", "general_asset_inventory"},
    {"infrastructure_dependencies", "infrastructure_and_hosting"},
    {"isolation_and_resilience", "availability_and_resilience"},
    {"vendor_access", "operations_and_support"},
]


def _area_same(actual: str, wanted: str) -> bool:
    """Whether two evidence-area labels name the same topic."""
    normalise = lambda value: re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")
    a, w = normalise(actual), normalise(wanted)
    if not a or not w:
        return False
    if a == w:
        return True
    return any(a in group and w in group for group in _AREA_ALIASES)


def words(text: str) -> set[str]:
    """Content words of a question, cut to their first five letters so "synchronise" meets "synchronises"."""
    return {w.lower()[:5] for w in _WORD.findall(text or "") if w.lower() not in _STOP}


_CAPTURE_TERM = re.compile(r"[\\$:/]|^[A-Z][a-z]+-[A-Z]|[a-z][A-Z]|^[A-Z][A-Za-z0-9]*[A-Z][a-z]|_")


def natural_terms(terms: list[str] | None) -> list[str]:
    """The phrases of a slot's ``search`` list that evidence claims can contain. Capture-file terms (a cmdlet such as
    Get-LocalUser, a path, a setting name such as NtpServer) never appear in a claim and are dropped."""
    return [t for t in (terms or []) if t.strip() and not _CAPTURE_TERM.search(t)]


def eligible(row: dict) -> bool:
    return (row.get("status") == "VERIFIED" and row.get("csa_area") not in _SKIP_AREAS
            and not str(row.get("evidence_id", "")).count(":")                      # another project's row
            and not (row.get("gap_or_action") or "").startswith("legacy L-")
            and not (row.get("claim") or "").lower().startswith(("possible answer to", "no evidence in the matrix", "searched for this and nothing matched")))


def candidates(rows: list[dict], question: str, look_for: list[str] | None = None, area: str = "",
               limit: int = 5, skip: set[str] | None = None) -> list[dict]:
    """[{id, claim, score}] best first. With ``look_for`` a row must hold one of its phrases and one word of the
    question; without it, three words of the question."""
    qwords, phrases = words(question), [p.lower() for p in natural_terms(look_for)]
    has_topic_vocabulary = bool(look_for)
    skip = {s.upper() for s in (skip or set())}
    scored = []
    for r in rows:
        if not eligible(r) or str(r.get("evidence_id", "")).upper() in skip:
            continue
        low = (r.get("claim") or "").lower()
        # a multi-word phrase is specific evidence of the topic; a single word ("manual", "backup") is weak, so one alone
        # does not qualify a row
        phrase_hits = sum(3 if " " in p else 1.5 for p in phrases if p in low)
        word_hits = len(qwords & words(low))
        in_area = _area_same(r.get("csa_area", ""), area)
        # a topic phrase (or two weak words) and a word of the question; or, failing that, three words of the question
        if phrases and not (phrase_hits >= 1.5 and word_hits >= (1 if phrase_hits >= 3 else 2)) and word_hits < 3:
            # A distinctive, multi-word service or product name can answer a
            # generic slot question without sharing its prose vocabulary. The
            # same-area bound keeps this as a review candidate, not an answer.
            if in_area and phrase_hits >= 3:
                scored.append((phrase_hits + word_hits + 0.5, r))
                continue
            continue
        # Some frame profiles use collector field names (for example
        # ``PartOfDomain``) rather than words that appear in the claim.  When
        # the row is already in the same topic area, one question-word match
        # is enough to surface it as a candidate.  This is still only a
        # candidate: the answer agent must read and judge the row.
        if has_topic_vocabulary and not phrases and in_area:
            # Collector-only vocabulary (for example Win32_ComputerSystem or
            # OSVersion) does not occur in the human-written claim.  The area
            # is the reliable bound in that case, so keep same-area verified
            # rows as review candidates even when literal overlap is zero.
            pass
        if not phrases and word_hits < (2 if in_area else 3):
            if not (has_topic_vocabulary and in_area):
                continue
        scored.append((phrase_hits + word_hits + (0.5 if area and r.get("csa_area") == area else 0), r))
    scored.sort(key=lambda x: (-x[0], str(x[1].get("evidence_id"))))
    return [{"id": r["evidence_id"], "claim": r.get("claim", ""), "score": s} for s, r in scored[:limit]]

"""Canonical, deterministic classification for V2 evidence rows.

Classification is routing metadata, not customer prose.  It is derived only from
the evidence row, indexed source title and the application's accepted/proposed
owned-host scope.  The original evidence row and its provenance remain the source
of truth.
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

CLASSIFIER_VERSION = "evidence-classification-v1"
_HOST = re.compile(r"\b[A-Z][A-Z0-9_-]{2,}[0-9][A-Z0-9_-]*\b", re.I)

_TOPICS = {
    "identity": ("identity", "access", "auth", "local group", "admin user", "privilege", "account"),
    "time": ("time synchronisation", "time synchronization", "time_status", "ntp", "chrony"),
    "dns": ("name resolution", "resolver", "dns", "nslookup"),
    "network": ("network", "listener", "route", "firewall", "connection", "socket", "port"),
    "storage": ("storage", "share", "backup", "database", "transfer", "scheduled task", "log_db"),
    "discovery": ("inventory", "host summary", "machine inventory", "asset", "role", "location"),
}
_SOURCE_TOPICS = {
    "identity": ("auth_configs", "local_groups", "admin users", "identity"),
    "time": ("03_time_status", "time_status", "ntp"),
    "dns": ("14_resolver", "41_dns_query_tests", "dns"),
    "network": ("10_listeners", "11_ip_route", "20_listening_ports", "21_established_connections", "31_firewall", "firewalld"),
    "storage": ("42_local_shares", "63_log_db", "backup", "scheduled_tasks", "database"),
    "discovery": ("traction power scada inventory", "host_summary", "machine inventory"),
}
_REQUIREMENTS = {
    "identity": ["SEP-ID"], "time": ["SEP-TIME"], "dns": ["SEP-DNS"],
    "network": ["SEP-NET"], "storage": ["SEP-STOR"], "discovery": ["SEP-GEN"],
}


def topics_for_text(value: str) -> list[str]:
    """Return stable topic names for a card title/question/terms."""
    text = str(value or "").lower()
    found = [topic for topic, terms in _TOPICS.items() if any(term in text for term in terms)]
    return found or ["discovery"]


def _text(row: dict) -> str:
    return " ".join(str(row.get(k) or "") for k in ("area", "question", "claim", "source_title", "excerpt")).lower()


def _environment(text: str, hosts: list[str]) -> tuple[str, str]:
    value = " ".join([text, *hosts]).lower()
    checks = (("production", (r"\bproduction\b", r"\bprod(?:uction)?\b", r"prd")),
              ("uat", (r"\buat\b", r"user acceptance")),
              ("development", (r"\bdev(?:elopment)?\b",)),
              ("test", (r"\btest(?:ing)?\b",)),
              ("shared", (r"\bshared\b", r"enterprise")))
    matches = [name for name, patterns in checks if any(re.search(p, value) for p in patterns)]
    if len(matches) == 1:
        return matches[0], "environment token"
    if len(matches) > 1:
        return "unknown", "conflicting environment tokens"
    return "unknown", "no environment token"


def _topic(row: dict) -> tuple[str, str]:
    value = _text(row)
    source = str(row.get("source_title") or "").lower()
    source_hits = [(topic, term) for topic, terms in _SOURCE_TOPICS.items() for term in terms if term in source]
    if source_hits:
        return source_hits[0][0], "source title: " + source_hits[0][1]
    hits = [(topic, term) for topic, terms in _TOPICS.items() for term in terms if term in value]
    if not hits:
        return "discovery", "default discovery classification"
    topics = {topic for topic, _ in hits}
    if len(topics) > 1:
        # Prefer the area/topic named first, but mark the decision as inferred.
        return hits[0][0], "multiple text topics: " + ", ".join(sorted(topics))
    return hits[0][0], "text: " + hits[0][1]


def _ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript("""
    CREATE TABLE IF NOT EXISTS evidence_classification (
      evidence_id TEXT PRIMARY KEY REFERENCES evidence(id), application_key TEXT NOT NULL,
      environment TEXT NOT NULL, topic TEXT NOT NULL, evidence_type TEXT NOT NULL,
      host_scope TEXT NOT NULL DEFAULT '[]', requirement_ids TEXT NOT NULL DEFAULT '[]',
      basis TEXT NOT NULL, confidence TEXT NOT NULL, classifier_version TEXT NOT NULL,
      classified_at TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
    );
    CREATE INDEX IF NOT EXISTS evidence_classification_app_topic
      ON evidence_classification(application_key, topic, environment);
    CREATE INDEX IF NOT EXISTS evidence_classification_evidence
      ON evidence_classification(evidence_id);
    """)


def classify_store(db: str | Path, application_key: str, *, commit: bool = True) -> dict:
    """Classify all non-rejected evidence for one application, idempotently."""
    path = Path(db)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        _ensure_schema(con)
        owned = [r[0] for r in con.execute(
            "SELECT host_name FROM application_scope WHERE application_key=? AND membership='owned' "
            "AND active=1 AND review_state IN ('accepted','proposed') ORDER BY host_name", (application_key,))]
        rows = [dict(r) for r in con.execute(
            "SELECT id, area, question, claim, source_title, excerpt, review_state FROM evidence "
            "WHERE review_state IS NULL OR review_state IN ('accepted','proposed') ORDER BY id")]
        classified = []
        for row in rows:
            text = _text(row)
            mentioned = sorted({h for h in owned if re.search(r"(?<![A-Z0-9])" + re.escape(h) + r"(?![A-Z0-9])", text, re.I)})
            env, env_basis = _environment(text, mentioned)
            topic, topic_basis = _topic(row)
            kind = str(row.get("source_title") or row.get("area") or "evidence").lower()
            evidence_type = ("firewall" if "firewall" in kind else
                             "connection" if "connection" in kind or "listener" in kind else
                             "database" if "database" in kind or "log_db" in kind else
                             "inventory" if topic == "discovery" else topic)
            basis = f"{topic_basis}; {env_basis}; owned-host scope" if mentioned else f"{topic_basis}; {env_basis}"
            confidence = "conflicting" if "conflicting" in env_basis else ("deterministic" if mentioned or "source title" in topic_basis else "inferred")
            classified.append((row["id"], application_key, env, topic, evidence_type,
                               json.dumps(mentioned), json.dumps(_REQUIREMENTS.get(topic, [])),
                               basis, confidence, CLASSIFIER_VERSION))
        if commit:
            con.execute("BEGIN")
            con.execute("DELETE FROM evidence_classification WHERE application_key=?", (application_key,))
            con.executemany("INSERT INTO evidence_classification "
                            "(evidence_id, application_key, environment, topic, evidence_type, host_scope, requirement_ids, basis, confidence, classifier_version) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?)", classified)
            con.commit()
        else:
            con.rollback()
        env_counts = Counter(r[2] for r in classified)
        topic_counts = Counter(r[3] for r in classified)
        return {"status": "OK", "application_key": application_key, "classifier_version": CLASSIFIER_VERSION,
                "classified": len(classified), "owned_hosts": len(owned),
                "environments": dict(sorted(env_counts.items())), "topics": dict(sorted(topic_counts.items()))}
    finally:
        con.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--application-key", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(json.dumps(classify_store(args.db, args.application_key, commit=not args.dry_run), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

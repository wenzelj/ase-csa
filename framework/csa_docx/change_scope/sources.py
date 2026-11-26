"""Assemble a bounded, provenance-preserving ChangeScope source context."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any, Mapping

from .contract import ChangeScopeContext, OpenItem, SourceRef
from .contract import HostGroup


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def _resolve_source(project_root: Path, project: Mapping[str, Any], requested: str | Path | None) -> tuple[Path | None, list[dict[str, str]]]:
    candidates: list[Path] = []
    configured = project.get("working_docx")
    if configured:
        candidates.append(Path(str(configured)).expanduser())
    if requested:
        candidate = Path(requested).expanduser()
        if not candidate.is_absolute():
            candidate = project_root / candidate
        candidates.insert(0, candidate)
    existing = [path.resolve() for path in candidates if path.is_file() and path.suffix.lower() == ".docx"]
    unique = list(dict.fromkeys(existing))
    if requested is not None and unique:
        requested_path = Path(requested).expanduser()
        if not requested_path.is_absolute():
            requested_path = project_root / requested_path
        requested_path = requested_path.resolve()
        if requested_path in unique:
            return requested_path, []
    if len(unique) == 1:
        return unique[0], []
    if len(unique) > 1 and requested is None:
        return None, [{"code": "AMBIGUOUS_SOURCE_DOCUMENT", "message": "select one current-state DOCX explicitly"}]
    if requested is not None and not unique:
        return None, [{"code": "SOURCE_DOCUMENT_MISSING", "message": str(requested)}]
    return None, [{"code": "SOURCE_DOCUMENT_MISSING", "message": "no registered current-state DOCX"}]


def build_context(*, project: Mapping[str, Any], environment: str, template_path: str | Path,
                  source_document: str | Path | None = None, facts: Mapping[str, Any] | None = None,
                  open_questions: list[Mapping[str, Any]] | None = None,
                  source_refs: list[SourceRef] | None = None) -> tuple[ChangeScopeContext | None, dict[str, Any]]:
    root = Path(str(project.get("project_root") or ".")).expanduser().resolve()
    diagnostics: list[dict[str, str]] = []
    if environment not in {"UAT", "PRD"}:
        diagnostics.append({"code": "ENVIRONMENT_REQUIRED", "message": "environment must be UAT or PRD"})
    template = Path(template_path).expanduser()
    if not template.is_absolute():
        template = root.parent / template
    if not template.is_file():
        diagnostics.append({"code": "TEMPLATE_MISSING", "message": str(template)})
    document, source_errors = _resolve_source(root, project, source_document)
    diagnostics.extend(source_errors)
    if diagnostics:
        return None, {"status": "BLOCKED", "diagnostics": diagnostics}
    assert document is not None
    resolved_facts = dict(facts or {})
    # V2 host rows are deterministic source data, not model interpretation.
    # Grouping is intentionally by role/site so each host remains visible and
    # the proposal can still require a human to confirm the grouping.
    work_dir = Path(str(project.get("work_dir") or ""))
    database = work_dir / "csa.sqlite"
    if "host_groups" not in resolved_facts and database.is_file():
        try:
            with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as con:
                rows = con.execute(
                    "SELECT h.name, h.role, h.site, s.evidence_ids, s.source_ref "
                    "FROM host h JOIN application_scope s ON s.host_name=h.name "
                    "WHERE h.status='active' AND s.application_key=? AND s.membership='owned' "
                    "AND s.active=1 AND s.review_state='accepted' ORDER BY h.name",
                    (str(project.get("key") or ""),),
                ).fetchall()
                if not rows:
                    rows = con.execute("SELECT name, role, site, '', '' FROM host WHERE status='active' ORDER BY name").fetchall()
            grouped: dict[tuple[str, str], list[str]] = {}
            for name, role, site, _evidence_ids, _source_ref in rows:
                grouped.setdefault((str(role or "Unclassified"), str(site or "Unknown site")), []).append(str(name))
            resolved_facts["host_groups"] = [
                {"group_id": f"G{index:02d}", "hosts": hosts, "site": site, "role": role,
                 "device_type": "host", "source": str(database)}
                for index, ((role, site), hosts) in enumerate(grouped.items(), 1)
            ]
        except sqlite3.Error:
            pass
    if "document_owner" not in resolved_facts:
        resolved_facts["document_owner"] = "TBC — project input required"
    host_groups = []
    for item in resolved_facts.get("host_groups", []):
        if isinstance(item, HostGroup):
            host_groups.append(item)
        elif isinstance(item, Mapping):
            host_groups.append(HostGroup(group_id=str(item.get("group_id") or "G-UNCONFIRMED"),
                                         hosts=tuple(str(host) for host in item.get("hosts", ())),
                                         site=str(item.get("site") or ""), role=str(item.get("role") or ""),
                                         device_type=str(item.get("device_type") or ""),
                                         source_refs=(SourceRef("database", "V2 host table", str(item.get("source") or database), status="VERIFIED"),)))
    context = ChangeScopeContext(
        project_key=str(project.get("key") or ""),
        environment=environment,
        system_name=str(project.get("application") or project.get("label") or project.get("key") or ""),
        source_document=str(document),
        source_hash=_hash(document),
        template_path=str(template.resolve()),
        template_hash=_hash(template),
        facts=resolved_facts,
        host_groups=host_groups,
        open_items=[OpenItem(question=str(item.get("question") or ""), owner=str(item.get("owner") or ""),
                             status=str(item.get("status") or "open"),
                             source_refs=tuple(item.get("source_refs") or ()))
                    for item in (open_questions or []) if item.get("question")],
        source_refs=list(source_refs or []),
    )
    return context, {"status": "READY", "context": context.to_dict()}


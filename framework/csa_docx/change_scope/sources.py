"""Assemble a bounded, provenance-preserving ChangeScope source context."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any, Mapping

from .contract import ChangeScopeContext, HostGroup, OpenItem, SourceFact, SourceRef


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def _source_ref(value: Mapping[str, Any] | None, *, default_source: Path,
                label: str, status: str = "UNKNOWN") -> SourceRef:
    value = value or {}
    raw_ids = value.get("evidence_ids", value.get("evidence_id", ()))
    if isinstance(raw_ids, str):
        raw_ids = (raw_ids,)
    return SourceRef(
        kind=str(value.get("kind") or "CSA"),
        label=str(value.get("label") or label),
        source=str(value.get("source") or default_source),
        evidence_ids=tuple(str(item) for item in (raw_ids or ())),
        anchor=str(value["anchor"]) if value.get("anchor") else None,
        status=str(value.get("status") or status),
        excerpt=str(value["excerpt"]) if value.get("excerpt") else None,
    )


def _refs(item: Mapping[str, Any], *, default_source: Path, label: str) -> tuple[SourceRef, ...]:
    refs = item.get("source_refs") or item.get("provenance") or ()
    if isinstance(refs, Mapping):
        refs = (refs,)
    result = tuple(_source_ref(ref if isinstance(ref, Mapping) else {},
                              default_source=default_source, label=label)
                   for ref in refs)
    if result:
        return result
    return (_source_ref(item, default_source=default_source, label=label),)


def _fact_groups(facts: Mapping[str, Any], *, source: Path,
                 host_groups: list[HostGroup], open_items: list[OpenItem],
                 fallback_refs: tuple[SourceRef, ...] = ()) -> dict[str, list[SourceFact]]:
    groups: dict[str, list[SourceFact]] = {}

    def add(group: str, name: str, value: Any, item: Mapping[str, Any] | None = None,
            status: str = "UNKNOWN") -> None:
        item = item or {}
        refs = _refs(item, default_source=source, label=f"ChangeScope {group}") if item else fallback_refs
        if not refs:
            refs = (_source_ref({}, default_source=source, label=f"ChangeScope {group}"),)
        groups.setdefault(group, []).append(SourceFact(name=name, value=value,
                                                        source_refs=refs, status=status))

    add("identity", "system_name", facts.get("system_name"), status="VERIFIED" if facts.get("system_name") else "UNKNOWN")
    add("identity", "environment", facts.get("environment"), status="VERIFIED" if facts.get("environment") else "UNKNOWN")
    add("identity", "document_owner", facts.get("document_owner"), status="VERIFIED" if facts.get("document_owner") and not str(facts.get("document_owner")).startswith("TBC") else "UNKNOWN")
    for key in ("dependencies", "csa_ratings", "discovery_required"):
        values = facts.get(key, ())
        if isinstance(values, Mapping):
            values = [{"name": name, "value": value} for name, value in values.items()]
        for index, value in enumerate(values or (), 1):
            item = value if isinstance(value, Mapping) else {"value": value}
            # Rating rows commonly keep their CSA reference fields inside the
            # value object.  Promote those fields to the fact provenance so
            # catalogue mapping cannot lose the evidence IDs.
            if key == "csa_ratings" and isinstance(item.get("value"), Mapping):
                rating_value = item["value"]
                if not (item.get("source_refs") or item.get("provenance") or
                        item.get("evidence_ids") or item.get("evidence_id")):
                    item = {**item, **rating_value}
            add(key, str(item.get("name") or item.get("id") or f"{key}-{index:02d}"),
                item.get("value", value), item, str(item.get("status") or "UNKNOWN"))
    # Operational statements are kept as individual, source-linked facts.  A
    # CSA may describe a service without establishing its owner or endpoint;
    # retain that qualification instead of manufacturing a value.
    operational = facts.get("operational_dependencies", facts.get("operational_facts", {}))
    aliases = {"dns": "dns", "name_resolution": "dns",
               "time": "time_synchronisation", "ntp": "time_synchronisation",
               "time_synchronisation": "time_synchronisation", "identity": "identity",
               "monitoring": "monitoring", "backup": "backup",
               "remote_access": "remote_access", "remote": "remote_access",
               "enterprise_services": "enterprise_services", "enterprise": "enterprise_services"}
    if isinstance(operational, Mapping):
        operational = list(operational.items())
    else:
        operational = [(item.get("name") or item.get("group") or item.get("id"), item)
                       for item in (operational or ()) if isinstance(item, Mapping)]
    for key, value in operational:
        group = aliases.get(str(key).casefold().replace("-", "_"))
        if not group:
            continue
        item = value if isinstance(value, Mapping) else {"value": value}
        fact_value = item.get("value", value)
        status = str(item.get("status") or ("VERIFIED" if item.get("established") is True else "UNKNOWN"))
        add(group, group, fact_value, item, status)
        question = item.get("question")
        if question and status.casefold() in {"open", "unknown", "not-established", "not_established"}:
            refs = _refs(item, default_source=source, label=f"ChangeScope {group}")
            if not any(existing.question == str(question) for existing in open_items):
                open_items.append(OpenItem(str(question), str(item.get("owner") or "Service owner"),
                                           "open", refs))
    for group in host_groups:
        groups.setdefault("accepted_owned_hosts", []).append(
            SourceFact(group.group_id, group.to_dict(), group.source_refs,
                       "VERIFIED" if group.source_refs and all(ref.status == "VERIFIED" for ref in group.source_refs) else "UNKNOWN"))
        groups.setdefault("sites_roles", []).append(
            SourceFact(group.group_id, {"site": group.site, "role": group.role,
                                        "device_type": group.device_type}, group.source_refs,
                       "VERIFIED" if group.source_refs and all(ref.status == "VERIFIED" for ref in group.source_refs) else "UNKNOWN"))
    for item in open_items:
        groups.setdefault("open_questions", []).append(
            SourceFact(item.question, item.to_dict(), item.source_refs, "OPEN"))
    for name in ("accepted_owned_hosts", "sites_roles", "dependencies", "csa_ratings", "discovery_required",
                 "dns", "time_synchronisation", "identity", "monitoring", "backup", "remote_access",
                 "enterprise_services", "open_questions"):
        if not groups.get(name):
            groups[name] = [SourceFact(
                "unknown", None, (_source_ref({}, default_source=source, label=f"ChangeScope {name}"),), "UNKNOWN")]
    return groups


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
    if "host_groups" not in resolved_facts and resolved_facts.get("accepted_owned_hosts"):
        resolved_facts["host_groups"] = resolved_facts["accepted_owned_hosts"]
    if "host_groups" not in resolved_facts and database.is_file():
        try:
            with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as con:
                host_columns = {row[1] for row in con.execute("PRAGMA table_info(host)")}
                scope_columns = {row[1] for row in con.execute("PRAGMA table_info(application_scope)")}
                device_column = "h.device_type" if "device_type" in host_columns else "'host'"
                scope_select = []
                for column in ("evidence_ids", "source_ref"):
                    scope_select.append(f"s.{column}" if column in scope_columns else "''")
                rows = con.execute(
                    f"SELECT h.name, h.role, h.site, {device_column}, {', '.join(scope_select)} "
                    "FROM host h JOIN application_scope s ON s.host_name=h.name "
                    "WHERE h.status='active' AND s.application_key=? AND s.membership='owned' "
                    "AND s.active=1 AND s.review_state='accepted' ORDER BY h.name",
                    (str(project.get("key") or ""),),
                ).fetchall()
            grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
            for name, role, site, device_type, evidence_ids, source_ref in rows:
                key = (str(role or "Unclassified"), str(site or "Unknown site"),
                       str(device_type or "host"))
                evidence = tuple(str(item).strip() for item in str(evidence_ids or "").replace(",", " ").split() if item.strip())
                ref = SourceRef("database", "V2 application scope", str(source_ref or database),
                                evidence_ids=evidence, status="VERIFIED")
                group = grouped.setdefault(key, {"hosts": [], "source_refs": []})
                group["hosts"].append(str(name))
                group["source_refs"].append(ref)
            resolved_facts["host_groups"] = [
                {"group_id": f"G{index:02d}", "hosts": value["hosts"], "site": site,
                 "role": role, "device_type": device_type, "source_refs": value["source_refs"],
                 "source": str(database)}
                for index, ((role, site, device_type), value) in enumerate(grouped.items(), 1)
            ]
        except sqlite3.Error:
            pass
    if "document_owner" not in resolved_facts:
        resolved_facts["document_owner"] = "TBC — project input required"
    if "operational_dependencies" not in resolved_facts:
        operational_keys = ("dns", "name_resolution", "time", "ntp", "time_synchronisation",
                            "identity", "monitoring", "backup", "remote_access", "remote",
                            "enterprise_services", "enterprise")
        direct_operational = {key: resolved_facts[key] for key in operational_keys if key in resolved_facts}
        if direct_operational:
            resolved_facts["operational_dependencies"] = direct_operational
    host_groups = []
    seen_hosts: set[str] = set()
    seen_groups: set[str] = set()
    for item in resolved_facts.get("host_groups", []):
        if isinstance(item, HostGroup):
            group = item
        elif isinstance(item, Mapping):
            inactive = str(item.get("status") or "active").casefold() not in {"active", "accepted"}
            rejected = (str(item.get("membership") or "owned").casefold() != "owned" or
                        str(item.get("review_state") or "accepted").casefold() != "accepted" or
                        bool(item.get("peer_only", False)))
            if inactive or rejected:
                continue
            refs = item.get("source_refs")
            if refs and isinstance(refs, (list, tuple)):
                source_refs = tuple(ref if isinstance(ref, SourceRef) else _source_ref(ref,
                    default_source=Path(str(item.get("source") or database)), label="host group") for ref in refs)
            else:
                source_refs = _refs(item, default_source=Path(str(item.get("source") or database)), label="host group")
            group = HostGroup(group_id=str(item.get("group_id") or "G-UNCONFIRMED"),
                              hosts=tuple(str(host) for host in item.get("hosts", ())),
                              site=str(item.get("site") or ""), role=str(item.get("role") or ""),
                              device_type=str(item.get("device_type") or ""), source_refs=source_refs)
        else:
            continue
        if group.group_id in seen_groups or any(host in seen_hosts for host in group.hosts):
            continue
        seen_groups.add(group.group_id)
        seen_hosts.update(group.hosts)
        host_groups.append(group)
    open_items = []
    for item in (open_questions or resolved_facts.get("open_questions", []) or []):
        if not isinstance(item, Mapping) or not item.get("question"):
            continue
        refs = item.get("source_refs") or ()
        if isinstance(refs, Mapping):
            refs = (refs,)
        open_items.append(OpenItem(
            question=str(item.get("question") or ""), owner=str(item.get("owner") or ""),
            status=str(item.get("status") or "open"),
            source_refs=tuple(ref if isinstance(ref, SourceRef) else _source_ref(
                ref, default_source=document, label="open question") for ref in refs)))
    fact_groups = _fact_groups({**resolved_facts, "system_name": str(project.get("application") or project.get("label") or project.get("key") or ""),
                               "environment": environment}, source=document, host_groups=host_groups, open_items=open_items,
                              fallback_refs=tuple(source_refs or ()))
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
        fact_groups=fact_groups,
        open_items=open_items,
        source_refs=list(source_refs or []),
    )
    return context, {"status": "READY", "context": context.to_dict()}


"""Typed, serialisable contracts for the Change Scope pipeline.

The contract deliberately keeps source facts, proposal decisions and generated
document state separate. It is dependency-light so the CLI and Browser can use
the same representation without importing either surface.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping


SCHEMA_VERSION = "change-scope-v1"
PROJECT_INPUT_SCHEMA_VERSION = "project-input-v1"


class FieldCategory(str, Enum):
    DOCUMENT_CONTROL = "document-control"
    SUMMARY = "summary"
    HOST_GROUP = "host-group"
    DEPENDENCY = "dependency"
    CATALOGUE = "catalogue"
    OPEN_ITEM = "open-item"
    SEP_TRACEABILITY = "sep-traceability"
    UNSUPPORTED = "unsupported"


class SourceClass(str, Enum):
    CSA_DERIVED = "csa-derived"
    FRAMEWORK_DERIVED = "framework-derived"
    PROJECT_INPUT = "project-input"
    DECISION_REQUIRED = "decision-required"


@dataclass(frozen=True)
class TemplateField:
    placeholder: str
    category: str
    section_anchor: str
    source_class: str
    required: bool
    validation_rule: str
    block_anchor: str
    occurrence: int
    output: bool = True

    @property
    def optional(self) -> bool:
        return not self.required

    def to_dict(self) -> dict[str, Any]:
        return _clean(asdict(self))


class LifecycleState(str, Enum):
    NOT_PREPARED = "not-prepared"
    NEEDS_INPUTS = "needs-inputs"
    READY_TO_DRAFT = "ready-to-draft"
    DRAFTING = "drafting"
    DRAFT_READY = "draft-ready"
    VALIDATION_BLOCKED = "validation-blocked"
    READY_TO_BUILD = "ready-to-build"
    BUILDING = "building"
    BUILT = "built"
    FAILED = "failed"


class LifecycleError(ValueError):
    """Raised when a proposal attempts an invalid lifecycle transition."""


_ALLOWED_TRANSITIONS: dict[LifecycleState, frozenset[LifecycleState]] = {
    LifecycleState.NOT_PREPARED: frozenset({LifecycleState.NEEDS_INPUTS, LifecycleState.READY_TO_DRAFT}),
    LifecycleState.NEEDS_INPUTS: frozenset({LifecycleState.NOT_PREPARED, LifecycleState.READY_TO_DRAFT}),
    LifecycleState.READY_TO_DRAFT: frozenset({LifecycleState.DRAFTING, LifecycleState.NOT_PREPARED}),
    LifecycleState.DRAFTING: frozenset({LifecycleState.DRAFT_READY, LifecycleState.FAILED}),
    LifecycleState.DRAFT_READY: frozenset({LifecycleState.VALIDATION_BLOCKED, LifecycleState.READY_TO_BUILD,
                                            LifecycleState.DRAFTING, LifecycleState.NOT_PREPARED}),
    LifecycleState.VALIDATION_BLOCKED: frozenset({LifecycleState.DRAFT_READY, LifecycleState.NOT_PREPARED}),
    LifecycleState.READY_TO_BUILD: frozenset({LifecycleState.BUILDING, LifecycleState.DRAFT_READY,
                                              LifecycleState.NOT_PREPARED}),
    LifecycleState.BUILDING: frozenset({LifecycleState.BUILT, LifecycleState.FAILED}),
    LifecycleState.BUILT: frozenset({LifecycleState.NOT_PREPARED, LifecycleState.BUILDING}),
    LifecycleState.FAILED: frozenset({LifecycleState.READY_TO_DRAFT, LifecycleState.DRAFTING,
                                      LifecycleState.BUILDING, LifecycleState.NOT_PREPARED}),
}


def _clean(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [_clean(item) for item in value]
    if isinstance(value, list):
        return [_clean(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _clean(item) for key, item in value.items()}
    if hasattr(value, "to_dict"):
        return _clean(value.to_dict())
    return value


def _hash_payload(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(_clean(dict(payload)), sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class SourceRef:
    kind: str
    label: str
    source: str
    evidence_ids: tuple[str, ...] = ()
    anchor: str | None = None
    status: str | None = None
    excerpt: str | None = None
    source_hash: str | None = None

    def __post_init__(self) -> None:
        if not self.kind or not self.label or not self.source:
            raise ValueError("SourceRef requires kind, label and source")

    def to_dict(self) -> dict[str, Any]:
        return _clean(asdict(self))


@dataclass(frozen=True)
class ClaimRef:
    """A proposal statement and the provenance required to publish it."""

    claim_id: str
    text: str
    source_refs: tuple[SourceRef, ...] = ()
    factual: bool = True
    section: str = ""

    def __post_init__(self) -> None:
        if not self.claim_id or not self.text:
            raise ValueError("ClaimRef requires claim_id and text")

    @property
    def project_input(self) -> bool:
        return any(ref.kind.casefold().replace("_", "-") == "project-input"
                   for ref in self.source_refs)

    def to_dict(self) -> dict[str, Any]:
        return {**_clean(asdict(self)),
                "source_refs": [ref.to_dict() for ref in self.source_refs],
                "provenance": "project input" if self.project_input else "CSA evidence"}


@dataclass(frozen=True)
class SourceFact:
    """One bounded fact together with the source that makes it usable."""

    name: str
    value: Any = None
    source_refs: tuple[SourceRef, ...] = ()
    status: str = "UNKNOWN"

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "value": _clean(self.value),
                "source_refs": [ref.to_dict() for ref in self.source_refs],
                "status": self.status}


@dataclass(frozen=True)
class ProjectInput:
    """A project-controlled value kept separate from CSA-derived facts."""

    field_name: str
    value: Any = None
    provenance: Any = "project-input"
    required_for_build: bool = False
    decision_status: str = "decision-required"

    def __post_init__(self) -> None:
        if not self.field_name:
            raise ValueError("ProjectInput requires field_name")

    @property
    def name(self) -> str:
        return self.field_name

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": PROJECT_INPUT_SCHEMA_VERSION,
                "field_name": self.field_name, "value": _clean(self.value),
                "provenance": _clean(self.provenance),
                "required_for_build": self.required_for_build,
                "decision_status": self.decision_status}


@dataclass(frozen=True)
class HostGroup:
    group_id: str
    hosts: tuple[str, ...] = ()
    site: str = ""
    role: str = ""
    device_type: str = ""
    source_refs: tuple[SourceRef, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {**_clean(asdict(self)), "source_refs": [ref.to_dict() for ref in self.source_refs]}


@dataclass(frozen=True)
class ScopeItem:
    item_id: str
    title: str
    applicability: str = "Decision required"
    reason: str = ""
    sep_ids: tuple[str, ...] = ()
    host_groups: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    option: str | None = None
    task: tuple[str, ...] = ()
    why: tuple[str, ...] = ()
    outcome: tuple[str, ...] = ()
    effort: str = ""
    operational_impact: str = ""
    stakeholders: tuple[str, ...] = ()
    source_refs: tuple[SourceRef, ...] = ()
    decision_required: bool = True
    claims: tuple[ClaimRef, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {**_clean(asdict(self)), "source_refs": [ref.to_dict() for ref in self.source_refs],
                "claims": [claim.to_dict() for claim in self.claims]}


@dataclass(frozen=True)
class OpenItem:
    question: str
    owner: str = ""
    status: str = "open"
    source_refs: tuple[SourceRef, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {**_clean(asdict(self)), "source_refs": [ref.to_dict() for ref in self.source_refs]}


@dataclass(frozen=True)
class ResolvedSection:
    """A serialisable, provenance-preserving result from a section resolver."""

    section: str
    values: Any = field(default_factory=dict)
    source_refs: tuple[SourceRef, ...] = ()
    unresolved_decisions: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"section": self.section, "values": _clean(self.values),
                "source_refs": [ref.to_dict() for ref in self.source_refs],
                "unresolved_decisions": _clean(self.unresolved_decisions)}


@dataclass
class ChangeScopeContext:
    project_key: str
    environment: str
    system_name: str
    source_document: str
    source_hash: str
    template_path: str
    template_hash: str
    host_groups: list[HostGroup] = field(default_factory=list)
    fact_groups: dict[str, list[SourceFact]] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    open_items: list[OpenItem] = field(default_factory=list)
    source_refs: list[SourceRef] = field(default_factory=list)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.environment not in {"UAT", "PRD"}:
            raise ValueError("environment must be UAT or PRD")
        if not self.project_key or not self.system_name:
            raise ValueError("project_key and system_name are required")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "project_key": self.project_key,
            "environment": self.environment,
            "system_name": self.system_name,
            "source_document": self.source_document,
            "source_hash": self.source_hash,
            "template_path": self.template_path,
            "template_hash": self.template_hash,
            "host_groups": [item.to_dict() for item in self.host_groups],
            "fact_groups": {name: [item.to_dict() for item in values]
                            for name, values in self.fact_groups.items()},
            "facts": _clean(self.facts),
            "open_items": [item.to_dict() for item in self.open_items],
            "source_refs": [item.to_dict() for item in self.source_refs],
            "diagnostics": _clean(self.diagnostics),
        }


@dataclass
class ScopeProposal:
    project_key: str
    environment: str
    system_name: str
    source_hash: str
    template_hash: str
    host_groups: list[HostGroup] = field(default_factory=list)
    items: list[ScopeItem] = field(default_factory=list)
    open_items: list[OpenItem] = field(default_factory=list)
    project_inputs: list[ProjectInput] = field(default_factory=list)
    document_fields: dict[str, Any] = field(default_factory=dict)
    traceability: list[dict[str, Any]] = field(default_factory=list)
    state: LifecycleState = LifecycleState.NOT_PREPARED
    run_id: str | None = None
    output_hash: str | None = None
    validation: dict[str, Any] = field(default_factory=dict)
    claims: list[ClaimRef] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.environment not in {"UAT", "PRD"}:
            raise ValueError("environment must be UAT or PRD")

    @property
    def content_hash(self) -> str:
        return _hash_payload(self.to_dict(include_validation=False, include_state=False))

    def transition(self, state: LifecycleState) -> None:
        if state == self.state:
            return
        allowed = _ALLOWED_TRANSITIONS.get(self.state, frozenset())
        if state not in allowed:
            raise LifecycleError(f"cannot transition {self.state.value} -> {state.value}")
        self.state = state

    def is_stale(self, *, source_hash: str, template_hash: str) -> bool:
        return self.source_hash != source_hash or self.template_hash != template_hash

    def to_dict(self, *, include_validation: bool = True, include_state: bool = True) -> dict[str, Any]:
        value = {
            "schema_version": SCHEMA_VERSION,
            "project_key": self.project_key,
            "environment": self.environment,
            "system_name": self.system_name,
            "source_hash": self.source_hash,
            "template_hash": self.template_hash,
            "host_groups": [item.to_dict() for item in self.host_groups],
            "items": [item.to_dict() for item in self.items],
            "open_items": [item.to_dict() for item in self.open_items],
            "project_input_schema_version": PROJECT_INPUT_SCHEMA_VERSION,
            "project_inputs": [item.to_dict() for item in self.project_inputs],
            "document_fields": _clean(self.document_fields),
            "traceability": _clean(self.traceability),
            "run_id": self.run_id,
            "output_hash": self.output_hash,
            "claims": [claim.to_dict() for claim in self.claims],
        }
        if include_state:
            value["state"] = self.state.value
        if include_validation:
            value["validation"] = _clean(self.validation)
        return value

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ScopeProposal":
        if value.get("schema_version") not in (None, SCHEMA_VERSION):
            raise ValueError(f"unsupported ChangeScope schema: {value.get('schema_version')}")
        def source_ref(value: Mapping[str, Any]) -> SourceRef:
            return SourceRef(**{**value, "evidence_ids": tuple(value.get("evidence_ids", []))})

        def claim_ref(value: Mapping[str, Any]) -> ClaimRef:
            return ClaimRef(claim_id=str(value.get("claim_id", value.get("id", ""))),
                            text=str(value.get("text", value.get("claim", ""))),
                            source_refs=tuple(source_ref(ref) for ref in value.get("source_refs", [])),
                            factual=bool(value.get("factual", True)),
                            section=str(value.get("section", "")))

        groups = [HostGroup(**{**item, "hosts": tuple(item.get("hosts", [])),
                               "source_refs": tuple(source_ref(ref) for ref in item.get("source_refs", []))})
                  for item in value.get("host_groups", [])]
        items = []
        for item in value.get("items", []):
            items.append(ScopeItem(**{**item, "source_refs": tuple(source_ref(ref) for ref in item.get("source_refs", [])),
                                      "sep_ids": tuple(item.get("sep_ids", [])),
                                      "host_groups": tuple(item.get("host_groups", [])),
                                      "depends_on": tuple(item.get("depends_on", [])),
                                      "task": tuple(item.get("task", [])), "why": tuple(item.get("why", [])),
                                      "outcome": tuple(item.get("outcome", [])),
                                      "stakeholders": tuple(item.get("stakeholders", [])),
                                      "claims": tuple(claim_ref(claim) for claim in item.get("claims", []))}))
        open_items = [OpenItem(**{**item, "source_refs": tuple(source_ref(ref) for ref in item.get("source_refs", []))})
                      for item in value.get("open_items", [])]
        project_inputs = [ProjectInput(
            field_name=str(item.get("field_name", item.get("name", ""))),
            value=item.get("value"), provenance=item.get("provenance", "project-input"),
            required_for_build=bool(item.get("required_for_build", False)),
            decision_status=str(item.get("decision_status", "decision-required")))
                          for item in value.get("project_inputs", [])]
        state = LifecycleState(value.get("state", LifecycleState.NOT_PREPARED.value))
        return cls(project_key=str(value["project_key"]), environment=str(value["environment"]),
                   system_name=str(value["system_name"]), source_hash=str(value["source_hash"]),
                   template_hash=str(value["template_hash"]), host_groups=groups, items=items,
                   open_items=open_items, project_inputs=project_inputs,
                   document_fields=dict(value.get("document_fields", {})),
                   traceability=list(value.get("traceability", [])), state=state,
                   run_id=value.get("run_id"), output_hash=value.get("output_hash"),
                   validation=dict(value.get("validation", {})),
                   claims=[claim_ref(claim) for claim in value.get("claims", [])])


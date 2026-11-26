from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi import HTTPException

from backend import commands, draft_workflow
from backend.models import CommandRequest

AGENTS = Path(__file__).resolve().parents[2]


def test_new_populated_inventory_appears_without_manifest_and_empty_heading_is_hidden(tmp_path, monkeypatch):
    class Result:
        parsed = {"nodes": [
            {"number": "4.5", "key": "NEW_INVENTORY", "kind": "register", "title": "New Inventory",
             "status": {"state": "answered"}},
            {"number": "4.9", "key": "UNTITLED", "kind": "empty", "title": ""},
            {"number": "5", "key": "REFERENCE", "kind": "reference", "title": "Reference"}]}
        stderr = ""

    monkeypatch.setattr(commands, "execute", lambda *a, **k: Result())
    snap = draft_workflow.snapshot(AGENTS, {"key": "test", "work_dir": str(tmp_path)})
    assert [(r['number'], r['key'], r['state']) for r in snap['sections']] == [
        ('4.5', 'NEW_INVENTORY', 'not-answered')]


def test_snapshot_offers_import_only_for_an_answered_document_with_no_framework_answers(tmp_path, monkeypatch):
    document = tmp_path / "answered.txt"
    document.write_text("4.5 New Inventory\nExisting answer text.\n", encoding="utf-8")

    class Result:
        parsed = {"nodes": [{"number": "4.5", "key": "NEW_INVENTORY", "kind": "register", "title": "New Inventory"}]}
        stderr = ""

    monkeypatch.setattr(commands, "execute", lambda *a, **k: Result())
    snap = draft_workflow.snapshot(AGENTS, {"key": "test", "work_dir": str(tmp_path / "work"), "working_docx": str(document)})
    assert snap["import_available"] is True

    cards = tmp_path / "work" / "cards"
    cards.mkdir(parents=True)
    (cards / "NEW_INVENTORY.manifest.json").write_text("{}")
    snap = draft_workflow.snapshot(AGENTS, {"key": "test", "work_dir": str(tmp_path / "work"), "working_docx": str(document)})
    assert snap["import_available"] is False


def test_answer_runs_as_one_interactive_job_with_the_chosen_model():
    op, argv = commands.build_argv(AGENTS, "tetra-reveloc", "answer", CommandRequest(target="3.4", options={"cli": "evo", "fresh": True}))
    assert argv[3:] == ["answer", "3.4", "--cli", "evo", "--fresh"]
    assert op.lock == "docx" and op.closes_word


def test_eagle_is_routed_to_the_configured_interactive_cli():
    import shlex

    op, argv = commands.build_argv(AGENTS, "tetra-reveloc", "answer", CommandRequest(target="3.4", options={"cli": "eagle"}))
    assert op.lock == "docx"
    assert argv[3:] == ["answer", "3.4", "--cli", "eagle"]
    config = (AGENTS / "cli.yaml").read_text()
    command = next(line.split(": ", 1)[1] for line in config.splitlines() if line.startswith("eagle_interactive: "))
    parts = shlex.split(command)
    assert parts[0] == "codex" and "exec" not in parts
    assert 'model="qwen3.8:27b"' in parts
    assert 'model_providers.eagle_ollama.base_url="http://192.168.0.120:11434/v1"' in parts


def test_smart_router_is_routed_to_the_configured_interactive_cli():
    op, argv = commands.build_argv(AGENTS, "traction-scada", "answer", CommandRequest(target="3.1", options={"cli": "smart_router"}))
    assert op.lock == "docx"
    assert argv[3:] == ["answer", "3.1", "--cli", "smart_router"]
    config = (AGENTS / "cli.yaml").read_text()
    command = next(line.split(": ", 1)[1] for line in config.splitlines() if line.startswith("smart_router_interactive: "))
    assert "--profile smart-router" in command
    assert "model=\"csa\"" in command


def test_refresh_runs_as_a_visible_one_shot_job():
    _op, argv = commands.build_argv(AGENTS, "tetra-reveloc", "refresh_draft", CommandRequest(options={"cli": "evo"}))
    assert argv[3:] == ["refresh-draft", "--cli", "evo"]


def test_answer_refuses_an_unknown_model_and_freeze_only_takes_v1():
    with pytest.raises(HTTPException):
        commands.build_argv(AGENTS, "tetra-reveloc", "answer", CommandRequest(target="3.4", options={"cli": "gpt"}))
    with pytest.raises(HTTPException):
        commands.build_argv(AGENTS, "tetra-reveloc", "freeze", CommandRequest(target="v2"))


def test_snapshot_marks_answered_stale_and_open(tmp_path, monkeypatch):
    work = tmp_path / "csa-work"
    (work / "cards").mkdir(parents=True)
    (work / "cards" / "TIME.manifest.json").write_text("{}")
    (work / "cards" / "TIME.answer.md").write_text("## B1 x\nUnknown: a\nUnknown: b\n")
    (work / "draft").mkdir()
    (work / "draft" / "changes-2026-10-08.md").write_text("| Time | Subsection | Change | Open questions |\n| --- | --- | --- | --- |\n| 08:25 | 3.4 Time (TIME) | 2 part(s) rewritten | 2 |\n")
    (work / "draft" / "open-questions.md").write_text("# Open\n\n## 3.4 Time (TIME)\n\n- [B1] a\n- [B1] b\n")

    class Result:
        parsed = {"nodes": [{"number": "3", "key": "C", "kind": "container", "title": "Domains"},
                            {"number": "3.4", "key": "TIME", "kind": "requirement-block", "title": "Time"},
                            {"number": "3.5", "key": "DNS", "kind": "requirement-block", "title": "DNS"}]}
        stderr = ""
    monkeypatch.setattr(commands, "execute", lambda *a, **k: Result())
    snap = draft_workflow.snapshot(AGENTS, {"key": "tetra-reveloc", "work_dir": str(work)})
    rows = {r["key"]: r for r in snap["sections"]}
    assert set(rows) == {"TIME", "DNS"}
    assert rows["TIME"]["state"] == "answered" and rows["TIME"]["open"] == 2
    assert rows["DNS"]["state"] == "not-answered"
    assert snap["changes"]["rows"][0]["subsection"] == "3.4 Time (TIME)"
    assert snap["open_questions"]["total"] == 2 and snap["stage"] == "draft"


def test_snapshot_uses_answer_sheet_time_after_answer_again(tmp_path, monkeypatch):
    work = tmp_path / "csa-work"
    cards = work / "cards"
    cards.mkdir(parents=True)
    manifest = cards / "TIME.manifest.json"
    manifest.write_text("{}")
    answer = cards / "TIME.answer.md"
    answer.write_text("## B1\nUnknown: a\n")
    answer_time = answer.stat().st_mtime

    class Result:
        parsed = {"nodes": [{"number": "3.4", "key": "TIME", "kind": "requirement-block", "title": "Time"}]}
        stderr = ""

    monkeypatch.setattr(commands, "execute", lambda *a, **k: Result())
    row = draft_workflow.snapshot(AGENTS, {"key": "p", "work_dir": str(work)})["sections"][0]
    assert row["answered_at"] is not None
    assert row["answered_at"].startswith(datetime.fromtimestamp(answer_time, timezone.utc).isoformat()[:19])


def test_snapshot_carries_the_rating_history_and_the_blocks_that_got_worse(tmp_path, monkeypatch):
    from csa_docx import rating_pass
    work = tmp_path / "csa-work"
    (work / "cards").mkdir(parents=True)
    (work / "cards" / "TIME.manifest.json").write_text("{}")
    for a, b in ((8.0, 7.0), (7.0, 7.0)):
        rating_pass.record(work, "TIME", {"B1": {"score": a, "reason": "r"}, "B2": {"score": b, "reason": "r"}})

    class Result:
        parsed = {"nodes": [{"key": "TIME", "number": "3.1", "title": "Time", "kind": "subsection"},
                            {"key": "NONE", "number": "3.2", "title": "None", "kind": "subsection"}]}
        stderr = ""

    monkeypatch.setattr(draft_workflow.commands, "execute", lambda *a, **k: Result())
    rows = {r["key"]: r for r in draft_workflow.snapshot(AGENTS, {"key": "p", "work_dir": str(work)})["sections"]}
    assert rows["TIME"]["rating"]["worse"] == ["B1"] and rows["TIME"]["rating"]["latest"] == 7.0
    assert rows["NONE"]["rating"] is None


def test_snapshot_reads_migrated_result_rating_when_json_history_is_missing(tmp_path, monkeypatch):
    from backend import draft_workflow
    work = tmp_path / "csa-work-v2"
    cards = work / "cards"
    cards.mkdir(parents=True)
    (cards / "TIME.manifest.json").write_text("{}")
    (cards / "TIME.RESULT.md").write_text(
        "## Answer rating\n\nAverage 6.6 (B1 6.3, B2 6.5).\n", encoding="utf-8")

    class Result:
        parsed = {"nodes": [{"key": "TIME", "number": "3.4", "title": "Time", "kind": "subsection"}]}
        stderr = ""

    monkeypatch.setattr(draft_workflow.commands, "execute", lambda *a, **k: Result())
    snap = draft_workflow.snapshot(AGENTS, {"key": "tetra-reveloc", "work_dir": str(work)})
    assert snap["sections"][0]["rating"]["latest"] == 6.6

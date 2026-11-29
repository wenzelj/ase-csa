from pathlib import Path
import shutil
from backend import scope_workflow
from backend.app import system_project

def test_browser_traction_scope_is_ready_and_owned_only(tmp_path):
    registered = system_project("traction-scada")
    project = dict(registered); project["work_dir"] = str(tmp_path)
    shutil.copy2(Path(registered["work_dir"]) / "csa.sqlite", tmp_path / "csa.sqlite")
    result = scope_workflow.prepare(project, {"environment": "UAT"})
    assert result["status"] == "READY"
    assert len(result["proposal"]["host_groups"]) == 18
    assert all(not host.startswith("10.") for group in result["proposal"]["host_groups"] for host in group["hosts"])
    assert result["proposal"]["document_fields"]["document_owner"].startswith("TBC")

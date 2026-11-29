from csa_docx.change_scope.cli import main

def test_cli_requires_environment(tmp_path, capsys):
    project = tmp_path / "project.json"; project.write_text('{"key":"x","application":"X","project_root":"."}')
    assert main(["prepare", "--project", str(project), "--template", str(tmp_path / "missing.docx")]) == 2
    assert "ENVIRONMENT_REQUIRED" in capsys.readouterr().out

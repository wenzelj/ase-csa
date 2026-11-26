"""Deterministic preview and package checks for ChangeScope outputs."""
from __future__ import annotations
import hashlib, subprocess
from pathlib import Path
import zipfile

def preview_scope_docx(path: str | Path, output_dir: str | Path | None = None) -> dict:
    source = Path(path).resolve()
    if not source.is_file(): return {"status": "NOT_FOUND", "path": str(source)}
    with zipfile.ZipFile(source) as package:
        bad = package.testzip()
        required = {"[Content_Types].xml", "word/document.xml"}
        missing = sorted(required - set(package.namelist()))
    result = {"status": "READY" if not bad and not missing else "BLOCKED", "path": str(source),
              "sha256": "sha256:" + hashlib.sha256(source.read_bytes()).hexdigest(),
              "package_error": bad, "missing_parts": missing}
    if result["status"] != "READY" or output_dir is None: return result
    target = Path(output_dir).resolve(); target.mkdir(parents=True, exist_ok=True)
    try:
        completed = subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(target), str(source)],
                                   capture_output=True, text=True, timeout=60)
        result["render_status"] = "READY" if completed.returncode == 0 else "BLOCKED"
        result["rendered"] = str(target / (source.stem + ".pdf"))
        if completed.returncode: result["render_error"] = completed.stderr[-500:]
    except (OSError, subprocess.SubprocessError) as exc:
        result["render_status"] = "UNAVAILABLE"; result["render_error"] = str(exc)
    return result

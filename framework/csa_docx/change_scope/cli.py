"""Standalone ChangeScope CLI used by Browser adapters and operators."""
from __future__ import annotations
import argparse, json
from pathlib import Path
from .prepare import prepare_scope

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="csa scope-proposal")
    ap.add_argument("operation", choices=("prepare", "status"))
    ap.add_argument("--project", required=True)
    ap.add_argument("--environment", choices=("UAT", "PRD"))
    ap.add_argument("--template", required=True)
    ap.add_argument("--source")
    ap.add_argument("--facts", type=Path)
    args = ap.parse_args(argv)
    project = json.loads(Path(args.project).read_text())
    facts = json.loads(args.facts.read_text()) if args.facts else {}
    proposal, result = prepare_scope(project=project, environment=args.environment,
                                     template_path=args.template, source_document=args.source, facts=facts)
    print(json.dumps(result if args.operation == "prepare" else (proposal.to_dict() if proposal else result), indent=2))
    return 0 if result.get("status") in {"READY", "NEEDS_INPUTS"} else 2

if __name__ == "__main__":
    raise SystemExit(main())

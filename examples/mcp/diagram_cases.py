#!/usr/bin/env python3
"""Create source-linked PageGuide architecture test evidence."""
import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills/pageguide/scripts"
sys.path.insert(0, str(SCRIPTS))

from herdr_integration import save_snapshot
from workspace_model import build_workspace

OUTPUT_ROOT = ROOT / "pageguide-output" / "diagram-cases"


def source_anchor(relative, anchor_id, quote, label, note, kind="explanation"):
    """Create an annotation at the unique source line containing quote."""
    path = ROOT / relative
    lines = path.read_text(encoding="utf-8").splitlines()
    matches = [number for number, line in enumerate(lines, 1) if quote in line]
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {quote!r} in {relative}, found {len(matches)}")
    line = matches[0]
    return {
        "id": anchor_id,
        "start_line": line,
        "end_line": line,
        "label": label,
        "note": note,
        "quote": quote,
        "kind": kind,
    }


def architecture_manifest():
    pageguide = "skills/pageguide/scripts/pageguide.py"
    workspace = "skills/pageguide/scripts/workspace_model.py"
    herdr = "skills/pageguide/scripts/herdr_integration.py"
    return {
        "version": 1,
        "title": "Current PageGuide evidence architecture",
        "view": "diagram",
        "root": str(ROOT),
        "files": [
            {
                "path": pageguide,
                "annotations": [source_anchor(
                    pageguide, "cli", "def main(argv=None):", "PageGuide CLI router",
                    "The command-line entry point selects capture, workspace, web, PDF, visual, and citation workflows.")],
            },
            {
                "path": workspace,
                "annotations": [source_anchor(
                    workspace, "workspace", "def build_workspace(manifest_path):",
                    "Workspace graph builder",
                    "The workspace builder reads an explicit manifest, validates source files and graph references, and embeds checked source text.")],
            },
            {
                "path": herdr,
                "annotations": [
                    source_anchor(
                        herdr, "snapshot", "def save_snapshot(doc, screenshot=None, source_url=None, original_screenshot=None,",
                        "Local evidence snapshot",
                        "Validated evidence is persisted locally and represented by pageguide.invalid citation URLs."),
                    source_anchor(
                        herdr, "resolve", "doc, index = load_snapshot(args.url)",
                        "Citation resolver",
                        "The citation handler resolves a local URL back to its immutable saved snapshot and selected annotation."),
                    source_anchor(
                        herdr, "viewer", "else: view_terminal(doc, index)",
                        "Interactive terminal viewer",
                        "A terminal citation opens the saved source, callouts, file tree, and authored diagram without rereading the repository."),
                ],
            },
        ],
        "flow": [
            {"id": "cli", "label": "CLI / pg skill", "kind": "input", "group": "Evidence authoring", "file": pageguide, "annotation": "cli"},
            {"id": "builder", "label": "Evidence model", "kind": "process", "group": "Evidence authoring", "file": workspace, "annotation": "workspace"},
            {"id": "snapshot", "label": "Local snapshot store", "kind": "database", "group": "Evidence routing", "file": herdr, "annotation": "snapshot"},
            {"id": "resolver", "label": "Citation handler", "kind": "tool", "group": "Evidence routing", "file": herdr, "annotation": "resolve"},
            {"id": "viewer", "label": "Terminal evidence UI", "kind": "output", "group": "Terminal experience", "file": herdr, "annotation": "viewer"},
        ],
        "edges": [
            {"from": "cli", "to": "builder", "label": "builds checked evidence"},
            {"from": "builder", "to": "snapshot", "label": "saves immutable document"},
            {"from": "snapshot", "to": "resolver", "label": "returns local citation"},
            {"from": "resolver", "to": "viewer", "label": "loads selected evidence"},
            {"from": "viewer", "to": "builder", "label": "node opens exact source"},
        ],
    }


def create_architecture_case():
    output = OUTPUT_ROOT / uuid4().hex
    output.mkdir(parents=True, exist_ok=False)
    manifest_path = output / "pageguide-architecture.json"
    manifest_path.write_text(json.dumps(architecture_manifest(), indent=2) + "\n", encoding="utf-8")
    document = build_workspace(manifest_path)
    citations = save_snapshot(document)
    result = {
        "test_case": "current-pageguide-architecture",
        "status": "passed",
        "nodes": len(document["flow"]),
        "edges": len(document["edges"]),
        "manifest": str(manifest_path),
        "citations": citations,
        "controls": "Ctrl-click; arrows select; Enter opens source; G toggles diagram; L toggles outline; q closes",
    }
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("architecture",), nargs="?", default="architecture")
    args = parser.parse_args()
    result = create_architecture_case()
    if result["nodes"] < 5 or result["edges"] < 4:
        raise RuntimeError("Architecture test did not create the expected graph.")
    print(json.dumps(result, indent=2))
    print("\nInteractive PageGuide architecture diagram:")
    print(result["citations"][0]["url"])
    print("Ctrl-click the citation. The diagram opens first; press G for source and G again to return.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

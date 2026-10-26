#!/usr/bin/env bash
# Build and validate a complex, source-linked PageGuide terminal diagram.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

PYTHON=${PYTHON:-python3}
MANIFEST="examples/diagram-connection/workspace.json"
CLI="skills/pageguide/scripts/pageguide.py"

if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3,9))'; then
    echo "Python 3.9+ is required." >&2
    exit 2
fi

echo "==> Validating complex diagram manifest and responsive layouts"
PYTHONPATH="skills/pageguide/scripts${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON" - "$MANIFEST" <<'PY'
import sys
from code_diagram import diagram, hit_node, move_node
from workspace_model import build_workspace

manifest = sys.argv[1]
doc = build_workspace(manifest)
assert doc["view"] == "diagram"
assert len(doc["flow"]) == 16, len(doc["flow"])
assert len(doc["edges"]) == 21, len(doc["edges"])
assert len(doc["files"]) == 5, len(doc["files"])

narrow = diagram(doc, 50)
wide = diagram(doc, 180)
dashboard = diagram(doc, 180, compact=True, sidebar=True)
assert narrow["columns"] == 1
assert wide["columns"] >= 4
assert dashboard["columns"] == 4
assert dashboard["compact"] and dashboard["sidebar"]
assert len(wide["rows"]) < len(narrow["rows"])
assert "↩" in "\n".join(dashboard["rows"])
assert "↻" in "\n".join(dashboard["rows"])
assert "PIPELINE STEPS" in "\n".join(dashboard["rows"])
assert "INGESTION AND STORAGE" in "\n".join(dashboard["rows"])
assert "⟦ ⛁ ⟧ DATABASE" in "\n".join(dashboard["rows"])
assert "① Document collector" in "\n".join(dashboard["rows"])
assert "writes raw records" in "\n".join(dashboard["rows"])
assert "[4→5] feeds quality gate" in "\n".join(dashboard["rows"])
traced = diagram(doc, 180, compact=True, sidebar=True, trace=7)
all_edges = diagram(doc, 180, compact=True, sidebar=True, all_edges=True)
assert traced["rails"] > dashboard["rails"]
assert all_edges["rails"] == len(doc["edges"])
for node in wide["nodes"]:
    assert hit_node(wide, node["x"] + 2, node["y"] + 2) == node["index"]
assert move_node(wide, 0, "right") == 1

print(f"    Files:      {len(doc['files'])}")
print(f"    Components: {len(doc['flow'])}")
print(f"    Connections:{len(doc['edges']):2d}")
print(f"    Layouts:    {narrow['columns']} narrow / {wide['columns']} expanded / {dashboard['columns']} dashboard columns")
PY

echo "==> Saving immutable PageGuide workspace evidence"
result=$("$PYTHON" "$CLI" workspace "$MANIFEST" --json)

"$PYTHON" - "$result" <<'PY'
import json
import sys

citations = json.loads(sys.argv[1])
if len(citations) != 16:
    raise SystemExit(f"Expected 16 source citations, received {len(citations)}")
url = citations[0]["url"]
print("    Snapshot citations: 16")
print("\nComplex diagram evidence (Ctrl-click inside Herdr):")
print(url)
PY

echo
echo "Diagram connection proof of concept completed successfully."
echo "In the PageGuide pane: arrows move, Enter opens source, +/- zooms, F traces, A shows all edges, L outlines, Q closes."

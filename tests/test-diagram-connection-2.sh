#!/usr/bin/env bash
# Tier 1 + Tier 2 proof of concept for the source-linked terminal diagram.
# Mirrors test-diagram-connection.sh: validate the manifest across responsive
# layouts, assert the new render features, save immutable PageGuide evidence and
# print a Ctrl-click Herdr link, then render live in the terminal.
# Standalone — does not touch the shipping code_diagram.py renderer.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

PYTHON=${PYTHON:-python3}
MANIFEST="examples/diagram-connection/workspace.json"
CLI="skills/pageguide/scripts/pageguide.py"
WIDTH=${WIDTH:-$( (tput cols 2>/dev/null || echo 151) )}

if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3,9))'; then
    echo "Python 3.9+ is required." >&2
    exit 2
fi

echo "==> Validating v2 render across responsive layouts and features"
PYTHONPATH="skills/pageguide/scripts${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON" - "$MANIFEST" <<'PY'
import re
import sys
from code_diagram_v2 import render
from diagram_viewer_v2 import hit_target, parent_focus
from workspace_model import build_workspace

doc = build_workspace(sys.argv[1])
assert doc["view"] == "diagram"
assert len(doc["flow"]) == 16, len(doc["flow"])
assert len(doc["edges"]) == 21, len(doc["edges"])
assert len(doc["files"]) == 5, len(doc["files"])

def plain(ansi):
    ansi = re.sub(r'\x1b\]8;;[^\x1b]*\x1b\\', '', ansi)
    return re.sub(r'\x1b\[[0-9;]*m', '', ansi)

narrow, nmeta = render(doc, width=60, root_dir=doc["root"])
wide, wmeta = render(doc, width=151, root_dir=doc["root"])

# responsive: one column when narrow, Archify's four-card swimlanes when wide
assert nmeta["columns"] == 1, nmeta["columns"]
assert wmeta["columns"] >= 4, wmeta["columns"]

# Tier 1 — truecolor material cards
assert "\x1b[0;48;2;" in wide, "expected 24-bit background fills (cards/shadows)"
assert "\x1b[0;38;2;" in wide, "expected 24-bit foreground colour"
# Tier 1 — every component is an OSC 8 source link
assert wide.count("\x1b]8;;file://") >= len(doc["flow"]), "each component should link to source"
# Tier 1 — kind legend + explicit stage headers/navigation
text = plain(wide)
assert "01 · INGESTION AND STORAGE" in text and "03 · ONLINE RAG" in text
assert "STAGES · click to zoom" in text and "STAGE HANDOFFS" in text
assert "[4]→[5] feeds quality" in text, "handoff must use evidence citation numbers"
stage_order = {group: i for i, group in enumerate(wmeta["stages"])}
adjacent_cross = 0
for edge in doc["edges"]:
    source = next(step for step in doc["flow"] if step["id"] == edge["from"])
    target = next(step for step in doc["flow"] if step["id"] == edge["to"])
    if (source["group"] != target["group"] and
            stage_order[target["group"]] == stage_order[source["group"]] + 1):
        adjacent_cross += 1
assert wmeta["stage_routes"] == adjacent_cross, (wmeta["stage_routes"], adjacent_cross)
assert "LEGEND" in text and "database" in text, "component legend"
assert "▣ semantic type" in text and "citation number + color" in text, "citation legend"
assert wmeta['crossing_policy'] == 'orthogonal-lanes'
assert wmeta['labeled_route_edges'] == wmeta['routed_edge_ids'], "every route needs text"
first_label = next(label for label in wmeta['relationship_labels'] if label['index'] == 0)
assert any(hit['index'] == 0 and hit['y'] == first_label['y'] + 1
           for hit in wmeta['edge_cell_hits']), "adjacent line must underline its label"
assert "writes" in text, "short Archify edge label must be on the spine"

# Tier 2 — orthogonal bridges, retained source ports and a complete ledger
assert "┄" in text and "┊" in text, "expected orthogonal dashed connectors"
assert "▿" in text, "expected a hollow handoff arrowhead"
assert len({port['index'] for port in wmeta['source_ports']}) == len(wmeta['source_ports'])
assert any(port['address'] == '01d' for port in wmeta['source_ports']), "processed store source port"
assert "[15]→[14] Retriever · searches chunks · Vector index" in text
assert "[14]→[15] Vector index · returns matches · Retriever" in text
assert "retains history" not in text  # self-loop is metadata-only in Archify theme
# Tier 2 — real immutable source evidence + click-driven semantic zoom
assert "SOURCE EVIDENCE" in text, "expected source-evidence panel"
assert "serving.py  L18-21" in text, "expected selected component source range"
assert '"answer": " | ".join(context)' in text, "expected actual cited source"
assert "browser screenshot" not in text, "synthetic placeholder must not appear"
stage = wmeta["stage_hits"][2]
assert hit_target(wmeta, stage["x"], stage["y"]) == ("stage", "Online RAG")
focused, fmeta = render(doc, width=151, root_dir=doc["root"], focus="Online RAG")
assert len(fmeta["nodes"]) == 4 and fmeta["focus_group"] == "Online RAG"
node = fmeta["node_hits"][1]
assert hit_target(fmeta, node["x"], node["y"]) == ("node", node["id"])
detail, dmeta = render(doc, width=151, root_dir=doc["root"], focus=node["id"])
assert len(dmeta["nodes"]) == 1 and dmeta["focus_node"] == node["index"]
source = dmeta["source_hits"][0]
assert hit_target(dmeta, source["x"], source["y"]) == ("source", node["index"])
assert "SOURCE EVIDENCE" in plain(detail)
assert doc["flow"][node["index"]]["file"] in plain(detail)
assert parent_focus(doc, dmeta) == "Online RAG"

print(f"    Files:       {len(doc['files'])}")
print(f"    Components:  {len(doc['flow'])}  (each links to source via OSC 8)")
print(f"    Connections: {len(doc['edges'])}  (spine arrows, orthogonal handoffs, ledger)")
print(f"    Layouts:     {nmeta['columns']} narrow / {wmeta['columns']} Archify columns")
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
echo "==> Live Tier 1 + Tier 2 render (truecolor terminal; OSC 8 links clickable in iTerm2/Kitty/WezTerm/VSCode)"
echo
PYTHONPATH="skills/pageguide/scripts${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON" - "$MANIFEST" "$WIDTH" <<'PY'
import sys
from code_diagram_v2 import render
from workspace_model import build_workspace

doc = build_workspace(sys.argv[1])
ansi, _ = render(doc, width=int(sys.argv[2]), root_dir=doc["root"])
print(ansi)
PY

echo
echo "Archify terminal render completed successfully."
echo "Compact cards in swimlanes · click stage/card to zoom · Enter opens source."
echo "Compare with the shipping renderer: ./test-diagram-connection.sh"

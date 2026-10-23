#!/usr/bin/env bash
# Tier 1 + Tier 2 proof of concept for the source-linked terminal diagram.
# Mirrors test-diagram-connection.sh: validate the manifest across responsive
# layouts, assert the new render features, save immutable PageGuide evidence and
# print a Ctrl-click Herdr link, then render live in the terminal.
# Standalone — does not touch the shipping code_diagram.py renderer.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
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

# responsive: a single column when narrow, a serpentine grid when wide
assert nmeta["columns"] == 1, nmeta["columns"]
assert wmeta["columns"] >= 4, wmeta["columns"]

# Tier 1 — truecolor material cards
assert "\x1b[0;48;2;" in wide, "expected 24-bit background fills (cards/shadows)"
assert "\x1b[0;38;2;" in wide, "expected 24-bit foreground colour"
# Tier 1 — every component is an OSC 8 source link
assert wide.count("\x1b]8;;file://") >= len(doc["flow"]), "each component should link to source"
# Tier 1 — kind legend + group headers
text = plain(wide)
assert "INGESTION AND STORAGE" in text and "ONLINE RAG" in text, "group headers"
assert "kinds:" in text and "database" in text, "kind legend"

# Tier 2 — braille-subpixel connectors
assert any(0x2800 <= ord(c) <= 0x28ff for c in wide), "expected braille connectors"
# Tier 2 — directional arrowheads (serpentine flips direction on reversed rows)
assert "▸" in text and "◂" in text, "expected both forward and reversed arrowheads"
# Tier 2 — back/cross edges folded into in-card reference chips (not long rails)
assert "⋯" in text and "↩" in text, "expected reference chips for back/cross edges"
assert "↻" in text, "expected self-loop badge (telemetry retains its own events)"
# Tier 2 — half-block inline evidence image + hover panel
assert "▀" in text, "expected half-block evidence image"
assert "HOVER PREVIEW" in text, "expected hover-preview panel"

print(f"    Files:       {len(doc['files'])}")
print(f"    Components:  {len(doc['flow'])}  (each links to source via OSC 8)")
print(f"    Connections: {len(doc['edges'])}  (spine drawn in braille, back/cross as chips)")
print(f"    Layouts:     {nmeta['columns']} narrow / {wmeta['columns']} serpentine columns")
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
echo "Tier 1 + Tier 2 proof of concept completed successfully."
echo "Cards carry source links · braille connectors snake the pipeline · back/cross edges are chips."
echo "Compare with the shipping renderer: ./test-diagram-connection.sh"

#!/usr/bin/env bash
# One focused test case for the upgraded staged, click-to-zoom diagram viewer.
#
# Usage:
#   ./test-diagram-stage-zoom.sh               # automated test
#   ./test-diagram-stage-zoom.sh --interactive # automated test, then open viewer
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

PYTHON=${PYTHON:-python3}
MANIFEST="examples/diagram-connection/workspace.json"
SCRIPTS="skills/pageguide/scripts"
CLI="$SCRIPTS/pageguide.py"
MODE=${1:-}

if [[ "$MODE" != "" && "$MODE" != "--interactive" ]]; then
  echo "Usage: $0 [--interactive]" >&2
  exit 2
fi

if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3,9))'; then
  echo "Python 3.9+ is required." >&2
  exit 2
fi

echo "==> Test case: system map -> Online RAG stage -> API gateway component"

PYTHONPATH="$SCRIPTS${PYTHONPATH:+:$PYTHONPATH}" \
  "$PYTHON" - "$MANIFEST" <<'PY'
import re
import sys

from code_diagram_v2 import render
from diagram_viewer_v2 import hit_target, parent_focus
from workspace_model import build_workspace


def plain(ansi):
    ansi = re.sub(r'\x1b\]8;;[^\x1b]*\x1b\\', '', ansi)
    return re.sub(r'\x1b\[[0-9;]*m', '', ansi)


doc = build_workspace(sys.argv[1])

# 1. The overview exposes connected, clickable stages and their handoffs.
overview, overview_meta = render(doc, width=151, root_dir=doc['root'])
overview_text = plain(overview)
assert 'STAGES · click to zoom' in overview_text
assert '03 · ONLINE RAG' in overview_text
assert 'STAGE HANDOFFS' in overview_text
assert 'LEGEND' in overview_text
assert '─▶ relationship' in overview_text  # crossing guarantee is asserted via meta below
assert overview_meta['crossing_policy'] == 'orthogonal-lanes'
assert overview_meta['labeled_route_edges'] == overview_meta['routed_edge_ids']
assert ' writes ' in overview_text  # consecutive-card bus label (compacted to one word)
assert '[15]→[14] Retriever · searches chunks · Vector index' in overview_text
assert '[15]→[14] searches chunks' in overview_text
assert overview_meta['stage_routes'] > 0
assert overview_meta['width'] == 151
edge_hit = [hit for hit in overview_meta['edge_hits'] if hit['index'] == 10][-1]
assert hit_target(overview_meta, edge_hit['x'], edge_hit['y']) == ('edge', 'edge:10')
edge_cell = next(hit for hit in overview_meta['edge_cell_hits']
                 if hit['index'] == 10 and
                 hit_target(overview_meta, hit['x'], hit['y']) == ('edge', 'edge:10'))
assert hit_target(overview_meta, edge_cell['x'], edge_cell['y']) == ('edge', 'edge:10')
edge_view, edge_meta = render(doc, width=220, root_dir=doc['root'], focus='edge:10')
assert edge_meta['focus_edge'] == 10
assert len(edge_meta['nodes']) == len(doc['flow'])
assert sum(node['highlighted'] for node in edge_meta['nodes']) == 2
assert 'CONNECTION HIGHLIGHT · [15] → [14]' in plain(edge_view)
# Focus keeps the full system map and dims the rest (no separate corridor panel);
# cross-stage routing now lives on the overview as labeled stage routes.
assert sum(not node['highlighted'] for node in edge_meta['nodes']) == len(doc['flow']) - 2
assert edge_meta['width'] == 220

online_rag = next(hit for hit in overview_meta['stage_hits']
                  if hit['group'] == 'Online RAG')
assert hit_target(overview_meta, online_rag['x'], online_rag['y']) == (
    'stage', 'Online RAG')

# 2. Clicking that hit target semantically zooms to exactly its four components.
stage_view, stage_meta = render(
    doc, width=151, root_dir=doc['root'], focus='Online RAG')
stage_text = plain(stage_view)
assert stage_meta['focus_group'] == 'Online RAG'
assert [node['id'] for node in stage_meta['nodes']] == [
    'question', 'api', 'orchestrator', 'retriever']
assert 'STAGE FOCUS · Online RAG' in stage_text

api = next(hit for hit in stage_meta['node_hits'] if hit['id'] == 'api')
assert hit_target(stage_meta, api['x'], api['y']) == ('node', 'api')

# 3. Clicking API gateway zooms again and exposes all direct relationships.
component_view, component_meta = render(
    doc, width=151, root_dir=doc['root'], focus='api')
component_text = plain(component_view)
assert component_meta['focus_node'] == 9
assert len(component_meta['nodes']) == 1
assert 'COMPONENT HIGHLIGHT · [10] API gateway' in component_text
assert 'press 0 to clear highlight' in component_text
assert 'DIRECT CONNECTIONS' in component_text
assert 'SOURCE EVIDENCE' in component_text
assert '[10] serving.py' in component_text
assert 'result = orchestrator(request["question"])' in component_text
assert 'Question · submits request · API' in component_text
assert 'API · dispatches question · Orchestrator' in component_text
assert 'Response · returns response · API' in component_text
assert 'API · updates interface · Question' in component_text

# Escape/back semantics: component -> stage -> map.
assert parent_focus(doc, component_meta) == 'Online RAG'
assert parent_focus(doc, stage_meta) is None
assert parent_focus(doc, overview_meta) is False

print('PASS')
print('  Overview: 4 connected stages with labeled cross-stage handoffs')
print('  Stage zoom: Online RAG contains 4 expected components')
print('  Node zoom: API gateway shows all 4 direct connections')
print('  Back path: component -> stage -> system map')
PY

echo
echo "==> Saving the showcase as an immutable PageGuide evidence panel"
RESULT=$("$PYTHON" "$CLI" workspace "$MANIFEST" --json)
EVIDENCE_URL=$("$PYTHON" - "$RESULT" <<'PY'
import json
import sys
citations = json.loads(sys.argv[1])
if not citations:
    raise SystemExit('PageGuide returned no workspace citations')
print(citations[0]['url'])
PY
)
echo
echo "Evidence panel (Ctrl-click this URL inside Herdr):"
echo "$EVIDENCE_URL"
echo "The citation opens the normal PageGuide evidence workspace; press G for the staged diagram."

if [[ "$MODE" == "--interactive" ]]; then
  if [[ ! -t 0 || ! -t 1 ]]; then
    echo "Interactive mode requires a real terminal." >&2
    exit 2
  fi
  echo
  echo "Manual check: click '03 Online RAG', then click 'API gateway'."
  echo "Expected: four stage cards, then one component with DIRECT CONNECTIONS."
  echo "This standalone preview skips the normal workspace. In evidence, press G to enter it."
  echo "Use Escape to go back, 0 for the map, G for workspace, Enter for source, and Q to quit."
  sleep 2
  PYTHONPATH="$SCRIPTS${PYTHONPATH:+:$PYTHONPATH}" \
    "$PYTHON" "$SCRIPTS/diagram_viewer_v2.py" "$MANIFEST"
else
  echo
  echo "Ctrl-click the evidence URL above, then press G for the embedded staged diagram."
  echo "Run '$0 --interactive' only for a standalone terminal preview."
fi

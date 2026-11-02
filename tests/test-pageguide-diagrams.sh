#!/usr/bin/env bash
# Viewable PageGuide diagram tests, including tldraw -> interactive terminal evidence.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

case_name=${1:-architecture}

run_architecture_pipeline() {
    echo "==> Test case 1: tldraw draws the current PageGuide architecture"
    echo "    The verified five-node graph is then saved as interactive terminal evidence."
    PAGEGUIDE_TLDRAW_CASE=architecture \
        PAGEGUIDE_MCP_HEADLESS=${PAGEGUIDE_MCP_HEADLESS:-0} \
        ./test-mcp.sh
}

run_source_diagram() {
    echo "==> Test case 2: source-linked architecture without opening tldraw"
    echo "    Builds the same terminal diagram directly from the current implementation."
    python3 examples/mcp/diagram_cases.py architecture
}

run_smoke() {
    echo "==> Test case 3: small tldraw conversion smoke test"
    echo "    Draws Coding Agent -> PageGuide Evidence and converts it to a terminal graph."
    PAGEGUIDE_TLDRAW_CASE=smoke \
        PAGEGUIDE_MCP_HEADLESS=${PAGEGUIDE_MCP_HEADLESS:-0} \
        ./test-mcp.sh
}

case "$case_name" in
    architecture|tldraw)
        run_architecture_pipeline
        ;;
    source)
        run_source_diagram
        ;;
    smoke)
        run_smoke
        ;;
    all)
        run_architecture_pipeline
        echo
        run_source_diagram
        echo
        run_smoke
        ;;
    *)
        echo "Usage: $0 [architecture|tldraw|source|smoke|all]" >&2
        exit 2
        ;;
esac

echo
echo "Diagram test cases completed successfully."
echo "Ctrl-click a printed pageguide.invalid citation in Herdr to view it."
echo "Diagram controls: arrows select, Enter opens source, G toggles diagram/source,"
echo "L toggles cards/outline, and q or Escape closes the viewer."

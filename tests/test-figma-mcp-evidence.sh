#!/usr/bin/env bash
# Remote Figma MCP -> verified FigJam -> PageGuide screenshot evidence.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
command -v pi >/dev/null 2>&1 || { echo "pi is required." >&2; exit 2; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
JSONL="$TMP/figma.jsonl"
PLAN_HINT=${FIGMA_PLAN_KEY:-"Call whoami and use its only plan. If there is more than one plan, stop without creating anything."}
PI=(pi -p --mode json --no-session --thinking low)
if [[ -n "${PAGEGUIDE_PI_MODEL:-}" ]]; then PI+=(--model "$PAGEGUIDE_PI_MODEL"); fi

PROMPT=$(cat <<EOF
Run exactly this Figma MCP smoke test:
1. Use tool_search to load whoami, generate_diagram, get_figjam, and get_screenshot from mcp__figma.
2. Plan selection: $PLAN_HINT
3. Create one FigJam diagram named "PageGuide Figma MCP Evidence Test" with this exact Mermaid:
   flowchart LR
     A["Figma MCP test"] -->|"captured by"| B["PageGuide Evidence"]
4. Inspect root node 0:1 with get_figjam and include node images.
5. Capture root node 0:1 with get_screenshot at maxDimension 1200.
Do not call any other tool, edit any existing file, or create any other Figma content. End after the screenshot succeeds.
EOF
)

"${PI[@]}" \
  --tools 'tool_search,mcp__figma__whoami,mcp__figma__generate_diagram,mcp__figma__get_figjam,mcp__figma__get_screenshot' \
  --system-prompt 'You are a deterministic MCP integration-test runner. Follow the requested tool sequence exactly and do not substitute tools.' \
  "$PROMPT" > "$JSONL"

python3 examples/mcp/remote_evidence.py figma "$JSONL"

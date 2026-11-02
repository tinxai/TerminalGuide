#!/usr/bin/env bash
# Install the isolated WebMCP test environment, run regression checks, and
# demonstrate a native WebMCP call against Scratch using PageGuide's local adapter.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

VENV=${PAGEGUIDE_WEBMCP_VENV:-"$HOME/.local/share/pageguide-webmcp-venv"}
PYTHON="$VENV/bin/python"
PLAYWRIGHT_VERSION=1.60.0

if [[ ! -x "$PYTHON" ]]; then
    echo "==> Creating isolated WebMCP environment: $VENV"
    python3 -m venv "$VENV"
fi

installed_version=$(
    "$PYTHON" -c 'import importlib.metadata as m; print(m.version("playwright"))' 2>/dev/null || true
)
if [[ "$installed_version" != "$PLAYWRIGHT_VERSION" ]]; then
    echo "==> Installing Playwright $PLAYWRIGHT_VERSION"
    "$PYTHON" -m pip install "playwright==$PLAYWRIGHT_VERSION"
fi

echo "==> Ensuring the WebMCP-compatible Chromium build is installed"
PLAYWRIGHT_SKIP_BROWSER_GC=1 "$PYTHON" -m playwright install chromium

echo "==> Running offline native-WebMCP regression checks"
"$PYTHON" tests/webmcp_check.py -v

stamp=$(date +%Y%m%d-%H%M%S)
OUTPUT="pageguide-output/scratch-webmcp-$stamp"
if [[ -e "$OUTPUT" ]]; then
    OUTPUT="$OUTPUT-$$"
fi

demo_args=(--demo-adapter -o "$OUTPUT")
if [[ "${PAGEGUIDE_WEBMCP_HEADLESS:-0}" != "1" ]]; then
    demo_args+=(--headed)
fi

echo "==> Running the Scratch WebMCP demonstration"
echo "    Output: $OUTPUT"
"$PYTHON" examples/webmcp/scratch_demo.py "${demo_args[@]}"

echo "==> PageGuide WebMCP result"
"$PYTHON" - "$OUTPUT/result.json" <<'PY'
import json
import sys

path = sys.argv[1]
with open(path, encoding="utf-8") as stream:
    result = json.load(stream)

print(f"Status:        {result.get('status')}")
print(f"Completed:     {result.get('task_completed')}")
print(f"Tool:          {result.get('adapter_tool')}")
print(f"Execution API: {result.get('execution_api')}")
print(f"Result file:   {path}")
print("\nPageGuide evidence (Ctrl-click inside Herdr):")
for section in ("probe_evidence", "final_evidence"):
    for citation in result.get(section, {}).get("citations", []):
        print(f"- {citation['label']}: {citation['url']}")

if not result.get("task_completed"):
    raise SystemExit("WebMCP demonstration did not complete.")
PY

echo
echo "WebMCP test completed successfully."
echo "In the PageGuide panel: D details, O compare, T text, 0 fit, Q close."

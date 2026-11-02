#!/usr/bin/env bash
# End-to-end MCP -> tldraw -> PageGuide screenshot-evidence test.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

VENV=${PAGEGUIDE_MCP_VENV:-"$HOME/.local/share/pageguide-mcp-venv"}
PYTHON="$VENV/bin/python"
MCP_VERSION=1.30.0
PLAYWRIGHT_VERSION=1.60.0

needs_venv=0
if [[ ! -x "$PYTHON" ]]; then
    needs_venv=1
elif ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3,10))'; then
    needs_venv=1
fi
if [[ "$needs_venv" == "1" ]]; then
    echo "==> Creating isolated MCP environment with Python 3.10+: $VENV"
    if command -v uv >/dev/null 2>&1; then
        uv venv --clear --python 3.13 "$VENV"
    elif python3 -c 'import sys; raise SystemExit(sys.version_info < (3,10))'; then
        rm -rf "$VENV"
        python3 -m venv "$VENV"
    else
        echo "Python 3.10+ is required. Install it or install uv." >&2
        exit 2
    fi
fi

versions=$(
    "$PYTHON" - <<'PY' 2>/dev/null || true
import importlib.metadata as m
for package in ('mcp', 'playwright'):
    try: print(package + '=' + m.version(package))
    except m.PackageNotFoundError: pass
PY
)
if ! grep -qx "mcp=$MCP_VERSION" <<<"$versions" || \
   ! grep -qx "playwright=$PLAYWRIGHT_VERSION" <<<"$versions"; then
    echo "==> Installing MCP $MCP_VERSION and Playwright $PLAYWRIGHT_VERSION"
    if command -v uv >/dev/null 2>&1; then
        uv pip install --python "$PYTHON" "mcp==$MCP_VERSION" "playwright==$PLAYWRIGHT_VERSION"
    else
        "$PYTHON" -m pip install "mcp==$MCP_VERSION" "playwright==$PLAYWRIGHT_VERSION"
    fi
fi

PLAYWRIGHT_SKIP_BROWSER_GC=1 "$PYTHON" -m playwright install chromium

echo "==> Checking MCP initialization, tool discovery, and read-only metadata"
"$PYTHON" examples/mcp/tldraw_client.py --info-only

client_args=()
if [[ "${PAGEGUIDE_TLDRAW_CASE:-smoke}" == "architecture" ]]; then
    echo "==> Calling create_pageguide_architecture through MCP"
    echo "    Test case: draw PageGuide architecture in tldraw, then open the same graph in the terminal"
    client_args+=(--architecture)
else
    echo "==> Calling create_evidence_flow through MCP"
    echo "    Test case: draw Coding Agent -> PageGuide Evidence in tldraw"
fi
if [[ "${PAGEGUIDE_MCP_HEADLESS:-0}" != "1" ]]; then
    client_args+=(--headed)
fi
"$PYTHON" examples/mcp/tldraw_client.py "${client_args[@]}"

echo
echo "tldraw MCP evidence test completed successfully."
echo "Ctrl-click the Web Evidence citation for the captured canvas or the interactive"
echo "diagram citation to navigate the verified tldraw graph inside the terminal."

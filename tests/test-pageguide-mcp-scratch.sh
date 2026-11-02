#!/usr/bin/env bash
# Install and exercise the standard-MCP Scratch server with PageGuide evidence.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

VENV=${PAGEGUIDE_MCP_VENV:-"$HOME/.local/share/pageguide-mcp-venv"}
PYTHON="$VENV/bin/python"
# FastMCP was renamed in SDK 2.x; this example intentionally pins the stable
# 1.x API used by the server and client below.
MCP_VERSION=1.30.0
PLAYWRIGHT_VERSION=1.60.0

needs_venv=0
if [[ ! -x "$PYTHON" ]]; then
    needs_venv=1
elif ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3,10))'; then
    needs_venv=1
fi
if [[ "$needs_venv" == "1" ]]; then
    echo "==> Creating isolated MCP environment with Python 3.10+ at: $VENV"
    if command -v uv >/dev/null 2>&1; then
        uv venv --clear --python 3.13 "$VENV"
    elif python3 -c 'import sys; raise SystemExit(sys.version_info < (3,10))'; then
        rm -rf "$VENV"
        python3 -m venv "$VENV"
    else
        echo "Python 3.10+ is required. Install it or install uv: https://docs.astral.sh/uv/" >&2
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

echo "==> Ensuring Chromium is installed"
PLAYWRIGHT_SKIP_BROWSER_GC=1 "$PYTHON" -m playwright install chromium

echo "==> Checking MCP initialization, discovery, and a read-only tool call"
"$PYTHON" examples/mcp/scratch_client.py --info-only

echo "==> Calling open_scratch_editor through the MCP stdio transport"
if [[ "${PAGEGUIDE_MCP_HEADLESS:-0}" == "1" ]]; then
    "$PYTHON" examples/mcp/scratch_client.py
else
    "$PYTHON" examples/mcp/scratch_client.py --headed
fi

echo
echo "Standard MCP Scratch test completed successfully."
echo "To add it to Pi, follow examples/mcp/README.md, then run /reload and /mcp."

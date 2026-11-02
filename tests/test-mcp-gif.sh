#!/usr/bin/env bash
# End-to-end MCP -> tldraw -> animated PageGuide evidence test.
# Same flow as test-mcp.sh, but the evidence is a GIF of the whole build: one
# frame per draw-and-verify step, replayable in the Herdr Web Evidence pane and
# written beside the run as a shareable build.gif. Everything stays local.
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
for package in ('mcp', 'playwright', 'pillow'):
    try: print(package + '=' + m.version(package))
    except m.PackageNotFoundError: pass
PY
)
# Pillow makes GIF assembly fast and high quality; the encoder falls back to a
# pure-Python writer when it is absent, so Pillow is a convenience, not required.
if ! grep -qx "mcp=$MCP_VERSION" <<<"$versions" || \
   ! grep -qx "playwright=$PLAYWRIGHT_VERSION" <<<"$versions" || \
   ! grep -qi '^pillow=' <<<"$versions"; then
    echo "==> Installing MCP $MCP_VERSION, Playwright $PLAYWRIGHT_VERSION, and Pillow"
    if command -v uv >/dev/null 2>&1; then
        uv pip install --python "$PYTHON" "mcp==$MCP_VERSION" "playwright==$PLAYWRIGHT_VERSION" pillow
    else
        "$PYTHON" -m pip install "mcp==$MCP_VERSION" "playwright==$PLAYWRIGHT_VERSION" pillow
    fi
fi

PLAYWRIGHT_SKIP_BROWSER_GC=1 "$PYTHON" -m playwright install chromium

echo "==> Checking MCP initialization, tool discovery, and read-only metadata"
"$PYTHON" examples/mcp/tldraw_client.py --info-only

echo "==> Calling create_evidence_flow through MCP"
echo "    Test case: draw and verify Coding Agent -> PageGuide Evidence in tldraw,"
echo "    capturing one frame per build step for an animated citation."
if [[ "${PAGEGUIDE_MCP_HEADLESS:-0}" == "1" ]]; then
    "$PYTHON" examples/mcp/tldraw_client.py
else
    "$PYTHON" examples/mcp/tldraw_client.py --headed
fi

echo
echo "tldraw MCP animated-evidence test completed successfully."
echo "Ctrl-click the printed citation in Herdr to watch the build replay in the Web Evidence pane"
echo "(Space play/pause, left/right step frames, [ ] speed). Open build.gif to share it."

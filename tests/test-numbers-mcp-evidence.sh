#!/usr/bin/env bash
# Exercise Numbers through real MCP stdio and return dual evidence.
set -euo pipefail
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
VENV=${PAGEGUIDE_MCP_VENV:-"$HOME/.local/share/pageguide-mcp-venv"}
PYTHON="$VENV/bin/python"
MCP_VERSION=1.30.0

if [[ ! -x "$PYTHON" ]]; then
  if command -v uv >/dev/null 2>&1; then uv venv --python 3.13 "$VENV"
  else python3 -m venv "$VENV"; fi
fi
if ! "$PYTHON" -c "import importlib.metadata as m; raise SystemExit(m.version('mcp') != '$MCP_VERSION')" 2>/dev/null; then
  if command -v uv >/dev/null 2>&1; then uv pip install --python "$PYTHON" "mcp==$MCP_VERSION"
  else "$PYTHON" -m pip install "mcp==$MCP_VERSION"; fi
fi

echo "==> MCP Numbers toy task: lowest revenue"
"$PYTHON" examples/mcp/numbers_calendar_client.py numbers

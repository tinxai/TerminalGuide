#!/usr/bin/env bash
# Exercise native macOS toy tasks through real MCP stdio and return dual evidence.
set -euo pipefail
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
APP=${1:-all}
VENV=${PAGEGUIDE_MCP_VENV:-"$HOME/.local/share/pageguide-mcp-venv"}
PYTHON="$VENV/bin/python"
MCP_VERSION=1.30.0
GUIDE_PATH=${PAGEGUIDE_GUIDE_PATH:-auto}
if [[ "$GUIDE_PATH" != auto && "$GUIDE_PATH" != manual ]]; then
  echo "PAGEGUIDE_GUIDE_PATH must be auto or manual." >&2
  exit 2
fi

if [[ ! -x "$PYTHON" ]]; then
  if command -v uv >/dev/null 2>&1; then uv venv --python 3.13 "$VENV"
  else python3 -m venv "$VENV"; fi
fi
if ! "$PYTHON" -c "import importlib.metadata as m; raise SystemExit(m.version('mcp') != '$MCP_VERSION')" 2>/dev/null; then
  if command -v uv >/dev/null 2>&1; then uv pip install --python "$PYTHON" "mcp==$MCP_VERSION"
  else "$PYTHON" -m pip install "mcp==$MCP_VERSION"; fi
fi

apps=(voice-memos voice-memo capcut stickies quicktime quicktimeplayer quicktime-player weather notes note chess)
if [[ "$APP" != all ]]; then apps=("$APP"); fi
for app in "${apps[@]}"; do
  echo "==> MCP native-app toy task: $app"
  if [[ "$app" == voice-memos || "$app" == voice-memo || "$app" == capcut ]]; then
    if [[ "${PAGEGUIDE_ALLOW_PRIVATE_APP_SCREENSHOT:-0}" != 1 ]]; then
      echo "Refusing to capture $app because its window may show existing private data." >&2
      echo "Review the window, then rerun with PAGEGUIDE_ALLOW_PRIVATE_APP_SCREENSHOT=1." >&2
      exit 2
    fi
    "$PYTHON" examples/mcp/native_apps_client.py "$app" \
      --allow-private-window --guide-path "$GUIDE_PATH" || true
  else
    "$PYTHON" examples/mcp/native_apps_client.py "$app" \
      --guide-path "$GUIDE_PATH" || true
  fi
done

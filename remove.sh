#!/bin/sh
# Remove all installer-managed PageGuide resources, with optional reinstall.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
AGENT_SKILL_DIR=${PAGEGUIDE_SKILL_DIR:-"$HOME/.agents/skills/pageguide"}
CLAUDE_SKILL_DIR=${PAGEGUIDE_CLAUDE_SKILL_DIR:-"$HOME/.claude/skills/pageguide"}
BIN_DIR=${PAGEGUIDE_BIN_DIR:-"$HOME/.local/bin"}
XDG_CONFIG_ROOT=${XDG_CONFIG_HOME:-"$HOME/.config"}
XDG_STATE_ROOT=${XDG_STATE_HOME:-"$HOME/.local/state"}
OPENCODE_AGENT="$XDG_CONFIG_ROOT/opencode/agents/pageguide-diff.md"
REMOVE_EVIDENCE=1
REMOVE_HERDR_STATE=1
REMOVE_SHELL_PATH=1
REINSTALL=0

usage() {
    cat <<'EOF'
Usage: ./remove.sh [options]

Remove PageGuide resources managed by setup.sh/install.py.

Options:
  --reinstall         Run ./setup.sh after removal
  --keep-evidence     Keep local evidence snapshots
  --keep-herdr-state  Keep PageGuide's Herdr plugin config and state
  --keep-shell-path   Keep the PageGuide PATH block in shell startup files
  -h, --help          Show this help

The script never removes this source checkout or arbitrary generated HTML/logs.
Environment overrides are the same as setup.sh: PAGEGUIDE_SKILL_DIR,
PAGEGUIDE_CLAUDE_SKILL_DIR, and PAGEGUIDE_BIN_DIR.
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --reinstall) REINSTALL=1 ;;
        --keep-evidence) REMOVE_EVIDENCE=0 ;;
        --keep-herdr-state) REMOVE_HERDR_STATE=0 ;;
        --keep-shell-path) REMOVE_SHELL_PATH=0 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "remove.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

# Refuse to delete paths that were not created by PageGuide's installer.
for skill_dir in "$AGENT_SKILL_DIR" "$CLAUDE_SKILL_DIR"; do
    if [ -e "$skill_dir" ] && [ ! -f "$skill_dir/.pageguide-managed" ]; then
        echo "remove.sh: refusing to remove unmanaged path: $skill_dir" >&2
        exit 1
    fi
done

LAUNCHER="$BIN_DIR/pageguide"
if [ -e "$LAUNCHER" ]; then
    if [ -L "$LAUNCHER" ] || ! grep -Fq '# PageGuide managed launcher' "$LAUNCHER"; then
        echo "remove.sh: refusing to remove unrelated launcher: $LAUNCHER" >&2
        exit 1
    fi
fi

# Unregister before deleting the linked plugin directory.
if command -v herdr >/dev/null 2>&1; then
    PLUGINS=$(herdr plugin list --plugin pageguide.evidence --json 2>/dev/null || true)
    if printf '%s' "$PLUGINS" | grep -Fq 'pageguide.evidence'; then
        herdr plugin unlink pageguide.evidence
    fi
else
    echo "WARNING: herdr is unavailable; plugin registration could not be checked." >&2
fi

rm -rf "$AGENT_SKILL_DIR" "$CLAUDE_SKILL_DIR"
rm -f "$LAUNCHER"
if [ -e "$OPENCODE_AGENT" ] && grep -Fq '# PageGuide managed OpenCode agent' "$OPENCODE_AGENT"; then
    rm -f "$OPENCODE_AGENT"
fi
echo "Removed installed skills and CLI launcher."

if [ "$REMOVE_SHELL_PATH" -eq 1 ]; then
    python3 - "$HOME/.zshrc" "$HOME/.bashrc" "$HOME/.profile" <<'PY'
from pathlib import Path
import sys
block = '\n# PageGuide CLI PATH\nexport PATH="$HOME/.local/bin:$PATH"\n'
for value in sys.argv[1:]:
    path = Path(value)
    if not path.exists():
        continue
    text = path.read_text(encoding='utf-8')
    updated = text.replace(block, '\n')
    if updated != text:
        path.write_text(updated, encoding='utf-8')
        print(f'Removed PageGuide PATH block: {path}')
PY
fi

if [ "$REMOVE_EVIDENCE" -eq 1 ]; then
    rm -rf "$XDG_STATE_ROOT/pageguide"
    echo "Removed evidence snapshots: $XDG_STATE_ROOT/pageguide"
fi

if [ "$REMOVE_HERDR_STATE" -eq 1 ]; then
    rm -rf \
        "$XDG_CONFIG_ROOT/herdr/plugins/config/pageguide.evidence" \
        "$XDG_STATE_ROOT/herdr/plugins/pageguide.evidence"
    echo "Removed PageGuide Herdr plugin config and state."
fi

cat <<'EOF'
PageGuide removal complete.

This checkout and user-created HTML reports or captured logs were not removed.
An already-running agent may retain the old skill instructions until restarted.
EOF

if [ "$REINSTALL" -eq 1 ]; then
    echo "Reinstalling with setup.sh..."
    exec "$SCRIPT_DIR/setup.sh"
fi

#!/bin/sh
# Freshly install PageGuide for Claude Code, configure its local three-app MCP
# server, and open a clean interactive test session.
set -eu

REPOSITORY="https://github.com/tinxai/pageguide_terminal.git"
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LOCAL_REPOSITORY=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
WORKSPACE="${PAGEGUIDE_TEST_WORKSPACE:-$HOME/.local/share/pageguide-big-arrow-test/claude-code-workspace}"
RECEIPT="$SCRIPT_DIR/claude-code-install-receipt.json"
SKILL_DIR="$HOME/.claude/skills/pg"
MCP_VENV="$HOME/.local/share/pageguide-apps-mcp-venv"
STAGING_HOME=
MODE=main

case "${1:-}" in
    "") ;;
    --local) MODE=local ;;
    -h|--help)
        echo "Usage: $0 [--local]"
        echo "  default  Freshly install the current GitHub main commit"
        echo "  --local  Freshly install local changes for pre-merge testing"
        exit 0
        ;;
    *) echo "Error: unknown option: $1" >&2; exit 2 ;;
esac

cleanup() {
    if [ -n "$STAGING_HOME" ] && [ -d "$STAGING_HOME" ]; then
        rm -rf "$STAGING_HOME"
    fi
}
trap cleanup EXIT HUP INT TERM

for command in git node npx python3 claude bigarrow; do
    command -v "$command" >/dev/null 2>&1 || {
        echo "Error: $command is required and was not found on PATH." >&2
        exit 1
    }
done

node -e '
const [major, minor] = process.versions.node.split(".").map(Number)
if (major < 22 || (major === 22 && minor < 20)) {
  console.error(`Error: Node.js 22.20+ is required; found ${process.version}.`)
  process.exit(1)
}
'

if [ "$MODE" = local ]; then
    [ -d "$LOCAL_REPOSITORY/.git" ] || {
        echo "Error: local repository not found at $LOCAL_REPOSITORY" >&2
        exit 1
    }
    INSTALL_SOURCE="$LOCAL_REPOSITORY"
    REVISION=$(git -C "$LOCAL_REPOSITORY" rev-parse --short HEAD)
    SOURCE_LABEL="local repository at $LOCAL_REPOSITORY (HEAD $REVISION plus working changes)"
else
    REVISION=$(git ls-remote "$REPOSITORY" refs/heads/main | awk 'NR == 1 { print $1 }')
    [ -n "$REVISION" ] || {
        echo "Error: could not resolve the repository's main branch." >&2
        exit 1
    }
    INSTALL_SOURCE="https://github.com/tinxai/pageguide_terminal/tree/$REVISION"
    SOURCE_LABEL="GitHub main commit $REVISION"
fi

echo "PageGuide source: $SOURCE_LABEL"
echo

# Check the selected source before touching the real Claude Code installation.
STAGING_HOME=$(mktemp -d "${TMPDIR:-/tmp}/pageguide-claude-check.XXXXXX")
echo "Preflighting the selected source in an isolated home..."
HOME="$STAGING_HOME" npx --yes skills add \
    "$INSTALL_SOURCE" \
    -g -a claude-code -s pg --copy -y --json >/dev/null
if [ ! -f "$STAGING_HOME/.claude/skills/pg/scripts/opencode_apps_server.py" ]; then
    echo "Error: the selected source does not contain the packaged app-arrow server." >&2
    if [ "$MODE" = main ]; then
        echo "Use --local now, or merge the app-arrow changes into main." >&2
    fi
    exit 1
fi
cleanup
STAGING_HOME=

if [ -e "$SKILL_DIR" ]; then
    echo
    echo "A global Claude Code pg skill already exists at:"
    echo "  $SKILL_DIR"
    printf "Remove and replace Claude Code's pg skill? [y/N] "
    read answer
    case "$answer" in
        y|Y|yes|YES) ;;
        *) echo "Cancelled without changing the installation."; exit 0 ;;
    esac
    npx --yes skills remove pg -g -a claude-code -y
fi

echo
echo "Installing $SOURCE_LABEL for Claude Code..."
npx --yes skills add \
    "$INSTALL_SOURCE" \
    -g -a claude-code -s pg --copy -y --json | tee "$RECEIPT"

[ -f "$SKILL_DIR/SKILL.md" ] || {
    echo "Error: installation did not create $SKILL_DIR/SKILL.md" >&2
    exit 1
}
SERVER="$SKILL_DIR/scripts/opencode_apps_server.py"
[ -f "$SERVER" ] || {
    echo "Error: the installed app-arrow server is missing." >&2
    exit 1
}

echo
echo "Preparing the local MCP Python environment..."
if [ ! -x "$MCP_VENV/bin/python" ]; then
    python3 -m venv "$MCP_VENV"
fi
"$MCP_VENV/bin/python" -m pip install --upgrade 'mcp==1.30.0'

echo
echo "Configuring pageguide-apps in Claude Code's user MCP settings..."
claude mcp remove --scope user pageguide-apps >/dev/null 2>&1 || true
claude mcp add --scope user pageguide-apps -- \
    "$MCP_VENV/bin/python" "$SERVER"

echo
echo "Checking bigarrow permissions..."
BIGARROW_STATUS=$(bigarrow doctor)
printf '%s\n' "$BIGARROW_STATUS"
printf '%s\n' "$BIGARROW_STATUS" | grep -q 'accessibility:.*granted' || {
    echo "Error: grant Accessibility permission to your terminal or Claude Code host." >&2
    exit 1
}
printf '%s\n' "$BIGARROW_STATUS" | grep -q 'screen recording:.*granted' || {
    echo "Error: grant Screen Recording permission to your terminal or Claude Code host." >&2
    exit 1
}

echo
echo "Checking the Claude Code MCP connection..."
MCP_LIST=$(claude mcp list)
printf '%s\n' "$MCP_LIST"
printf '%s\n' "$MCP_LIST" | grep -q 'pageguide-apps.*Connected' || {
    echo "Error: pageguide-apps is not connected in Claude Code." >&2
    exit 1
}

mkdir -p "$WORKSPACE"
cat > "$WORKSPACE/TESTING.md" <<EOF
# PageGuide live-arrow test for Claude Code

Installed source:

\`$SOURCE_LABEL\`

Ask Claude Code:

> Use /pg and the pageguide-apps MCP tools. Check app-arrow status, open Weather,
> verify the accessible Search target, and display a live big arrow pointing to
> Search. Wait for me to click it. Do not give me text-only instructions.

The arrow should disappear when you click Search. PageGuide must verify every
accessible target and must not guess screen coordinates.
EOF

echo
echo "Fresh Claude Code installation and MCP checks passed."
echo "Receipt:  $RECEIPT"
echo "Workspace: $WORKSPACE"
echo
echo "Starting Claude Code. Ask the question in TESTING.md."
echo

cd "$WORKSPACE"
exec claude

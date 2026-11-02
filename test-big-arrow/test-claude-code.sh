#!/bin/sh
# Freshly install PageGuide, its bigarrow runtime, and its Claude Code MCP server,
# then open an unprompted clean session for normal feature use.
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
LAUNCH=1

for argument in "$@"; do
    case "$argument" in
        --local) MODE=local ;;
        --check-only) LAUNCH=0 ;;
        -h|--help)
            echo "Usage: $0 [--local] [--check-only]"
            echo "  default       Freshly install main, check readiness, and open Claude Code"
            echo "  --local       Freshly install this checkout instead of GitHub main"
            echo "  --check-only  Freshly install and check readiness without opening Claude Code"
            exit 0
            ;;
        *) echo "Error: unknown option: $argument" >&2; exit 2 ;;
    esac
done

cleanup() {
    if [ -n "$STAGING_HOME" ] && [ -d "$STAGING_HOME" ]; then
        rm -rf "$STAGING_HOME"
    fi
}
trap cleanup EXIT HUP INT TERM

for command in git node npx python3 claude; do
    command -v "$command" >/dev/null 2>&1 || {
        echo "Error: $command is required and was not found on PATH." >&2
        exit 1
    }
done

install_bigarrow() {
    if command -v bigarrow >/dev/null 2>&1; then
        return
    fi
    command -v brew >/dev/null 2>&1 || {
        echo "Error: Homebrew is required to install bigarrow on macOS." >&2
        echo "Install Homebrew from https://brew.sh, then run this script again." >&2
        exit 1
    }
    echo "Installing bigarrow and its runtime dependencies..."
    brew install franzenzenhofer/tap/bigarrow
}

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

install_bigarrow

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

echo
echo "Fresh feature readiness"
echo "  [PASS] 1. MCP connected: pageguide-apps in Claude Code"
echo "  [PASS] 2. bigarrow connected: executable and macOS permissions ready"
echo "  [PASS] 3. Skill installed fresh: $SKILL_DIR"
echo
echo "Fresh Claude Code installation, dependencies, and MCP checks passed."
echo "Receipt:  $RECEIPT"
echo "Workspace: $WORKSPACE"

if [ "$LAUNCH" -eq 0 ]; then
    echo "Check-only mode complete; Claude Code was not launched."
    exit 0
fi

echo
echo "Starting Claude Code. Ask your normal app-guide question; no test prompt is injected."
echo

cd "$WORKSPACE"
exec claude

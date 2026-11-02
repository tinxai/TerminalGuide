#!/bin/sh
# Freshly install PageGuide from GitHub main, configure its OpenCode app-arrow
# server, and open a clean interactive test session.
set -eu

REPOSITORY="https://github.com/tinxai/pageguide_terminal.git"
SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
LOCAL_REPOSITORY=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
WORKSPACE="${PAGEGUIDE_TEST_WORKSPACE:-$HOME/.local/share/pageguide-big-arrow-test/opencode-workspace}"
RECEIPT="$SCRIPT_DIR/install-receipt.json"
SKILL_DIR="$HOME/.agents/skills/pg"
STAGING_HOME=
MODE=main

case "${1:-}" in
    "") ;;
    --local) MODE=local ;;
    -h|--help)
        echo "Usage: $0 [--local]"
        echo "  default  Freshly install the current GitHub main commit"
        echo "  --local  Freshly install the local repository changes for pre-merge testing"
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

for command in git node npx python3 opencode bigarrow; do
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

# Verify the remote snapshot before replacing a working global installation.
STAGING_HOME=$(mktemp -d "${TMPDIR:-/tmp}/pageguide-source-check.XXXXXX")
echo "Preflighting the selected source in an isolated home..."
HOME="$STAGING_HOME" npx --yes skills add \
    "$INSTALL_SOURCE" \
    -g -a opencode -s pg --copy -y --json >/dev/null
if [ ! -f "$STAGING_HOME/.agents/skills/pg/scripts/opencode_apps_server.py" ]; then
    echo "Error: the selected source does not contain the packaged OpenCode app-arrow server." >&2
    if [ "$MODE" = main ]; then
        echo "Use --local now, or merge the app-arrow changes into main." >&2
    fi
    exit 1
fi
cleanup
STAGING_HOME=

if [ -e "$SKILL_DIR" ]; then
    echo "A global pg skill already exists at:"
    echo "  $SKILL_DIR"
    echo
    echo "A fresh installation removes pg from every agent before reinstalling it"
    echo "for OpenCode. No other skill will be removed."
    printf "Continue? [y/N] "
    read answer
    case "$answer" in
        y|Y|yes|YES) ;;
        *) echo "Cancelled without changing the installation."; exit 0 ;;
    esac
    npx --yes skills remove pg -g -y
fi

echo
echo "Installing $SOURCE_LABEL for OpenCode..."
npx --yes skills add \
    "$INSTALL_SOURCE" \
    -g -a opencode -s pg --copy -y --json | tee "$RECEIPT"

[ -f "$SKILL_DIR/SKILL.md" ] || {
    echo "Error: installation did not create $SKILL_DIR/SKILL.md" >&2
    exit 1
}
[ -f "$SKILL_DIR/scripts/pageguide.py" ] || {
    echo "Error: the installed PageGuide program is missing." >&2
    exit 1
}
[ -f "$SKILL_DIR/scripts/opencode_apps_server.py" ] || {
    echo "Error: the installed source does not contain the OpenCode app-arrow server." >&2
    exit 1
}

echo
echo "Validating the installed skill..."
grep -q '^name: pg$' "$SKILL_DIR/SKILL.md"
python3 "$SKILL_DIR/scripts/pageguide.py" --version

echo
echo "Configuring the allowlisted Numbers, Weather, and Stickies MCP server..."
python3 "$SKILL_DIR/scripts/pageguide.py" setup --opencode-mcp
opencode reload >/dev/null

echo
echo "Checking bigarrow permissions..."
BIGARROW_STATUS=$(bigarrow doctor)
printf '%s\n' "$BIGARROW_STATUS"
printf '%s\n' "$BIGARROW_STATUS" | grep -q 'accessibility:.*granted' || {
    echo "Error: grant Accessibility permission to your terminal/OpenCode host." >&2
    exit 1
}
printf '%s\n' "$BIGARROW_STATUS" | grep -q 'screen recording:.*granted' || {
    echo "Error: grant Screen Recording permission to your terminal/OpenCode host." >&2
    exit 1
}

echo
echo "Checking the OpenCode MCP connection..."
MCP_LIST=$(opencode mcp list)
printf '%s\n' "$MCP_LIST"
printf '%s\n' "$MCP_LIST" | grep -q 'pageguide-apps.*connected' || {
    echo "Error: pageguide-apps is not connected." >&2
    exit 1
}

mkdir -p "$WORKSPACE"
cat > "$WORKSPACE/TESTING.md" <<EOF
# PageGuide live-arrow test

Installed source:

\`$SOURCE_LABEL\`

Start with this safe one-control test:

> Use the pg skill and pageguide-apps tools. Check app-arrow status, open Weather,
> verify the accessible Search target, and display a live big arrow pointing to
> Search. Wait for me to click it. Do not give me text-only instructions.

The arrow should disappear when you click Search. You can then ask for an ordered
multi-step guide in Numbers or Stickies. PageGuide must verify every accessible
target and must not guess screen coordinates.
EOF

echo
echo "Fresh installation and MCP checks passed."
echo "Receipt:  $RECEIPT"
echo "Workspace: $WORKSPACE"
echo
echo "Starting a clean standalone OpenCode session."
echo "Ask the question in TESTING.md when OpenCode opens."
echo

cd "$WORKSPACE"
exec opencode --standalone "$WORKSPACE"

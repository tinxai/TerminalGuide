#!/bin/sh
# Set up PageGuide for Codex, Pi, Claude Code, and Herdr.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
AGENT_SKILL_DIR=${PAGEGUIDE_SKILL_DIR:-"$HOME/.agents/skills/pageguide"}
CLAUDE_SKILL_DIR=${PAGEGUIDE_CLAUDE_SKILL_DIR:-"$HOME/.claude/skills/pageguide"}
BIN_DIR=${PAGEGUIDE_BIN_DIR:-"$HOME/.local/bin"}
INSTALL_CLAUDE=1
INSTALL_HERDR=1
UPDATE_SHELL=1
CONFIGURE_PI=1
HERDR_RESTART_REQUIRED=0
SMOKE_DIR=
cleanup() {
    if [ -n "$SMOKE_DIR" ]; then
        rm -rf "$SMOKE_DIR"
    fi
}
trap cleanup EXIT HUP INT TERM

usage() {
    cat <<'EOF'
Usage: sh setup.sh [options]

Install PageGuide and make it available to Codex, Pi, Claude Code, and Herdr.

Options:
  --no-claude      Do not install the Claude Code skill copy
  --no-herdr       Do not register the Herdr evidence plugin
  --no-shell-path  Do not add ~/.local/bin to the shell startup file
  --no-pi-config   Do not configure Pi link compatibility
  -h, --help       Show this help

Environment overrides:
  PAGEGUIDE_SKILL_DIR         Shared Codex/Pi skill directory
  PAGEGUIDE_CLAUDE_SKILL_DIR Claude Code skill directory
  PAGEGUIDE_BIN_DIR           CLI directory
  PAGEGUIDE_PI_SETTINGS       Pi settings.json path
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --no-claude) INSTALL_CLAUDE=0 ;;
        --no-herdr) INSTALL_HERDR=0 ;;
        --no-shell-path) UPDATE_SHELL=0 ;;
        --no-pi-config) CONFIGURE_PI=0 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "setup.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

command -v python3 >/dev/null 2>&1 || {
    echo "setup.sh: Python 3.9+ is required." >&2
    exit 1
}
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else "Python 3.9+ is required.")'

# Claude Code uses its own skill directory. Install it first, then install the
# shared copy last so the pageguide launcher points at the canonical shared copy.
if [ "$INSTALL_CLAUDE" -eq 1 ] && command -v claude >/dev/null 2>&1; then
    python3 "$SCRIPT_DIR/install.py" \
        --skill-dir "$CLAUDE_SKILL_DIR" \
        --bin-dir "$BIN_DIR"
fi
python3 "$SCRIPT_DIR/install.py" \
    --skill-dir "$AGENT_SKILL_DIR" \
    --bin-dir "$BIN_DIR"

# Pi's fullscreen TUI captures mouse events before Herdr can process OSC 8 link
# activation. Use regular mode and force hyperlink rendering so Ctrl-clicking a
# PageGuide citation reaches Herdr just as it does from OpenCode. Preserve every
# unrelated Pi setting and write atomically. A user can opt out when they prefer
# fullscreen mode and its terminal-specific modified-click workaround.
if [ "$CONFIGURE_PI" -eq 1 ] && { command -v pi >/dev/null 2>&1 || [ -d "$HOME/.pi/agent" ]; }; then
    PI_SETTINGS=${PAGEGUIDE_PI_SETTINGS:-"$HOME/.pi/agent/settings.json"}
    python3 - "$PI_SETTINGS" <<'PY'
from pathlib import Path
import json
import os
import sys
import tempfile

path = Path(sys.argv[1]).expanduser()
try:
    settings = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
except json.JSONDecodeError as exc:
    raise SystemExit(f'setup.sh: invalid Pi settings JSON in {path}: {exc}')
if not isinstance(settings, dict):
    raise SystemExit(f'setup.sh: Pi settings must be a JSON object: {path}')
terminal = settings.get('terminal')
if terminal is None:
    terminal = {}
elif not isinstance(terminal, dict):
    raise SystemExit(f'setup.sh: Pi terminal settings must be a JSON object: {path}')
changed = settings.get('tuiMode') != 'regular' or terminal.get('hyperlinks') is not True
settings['tuiMode'] = 'regular'
terminal['hyperlinks'] = True
settings['terminal'] = terminal
# Remove an obsolete dotted key written by earlier PageGuide setup versions.
settings.pop('terminal.hyperlinks', None)
path.parent.mkdir(parents=True, exist_ok=True)
fd, temporary = tempfile.mkstemp(prefix='.pageguide-pi-', dir=path.parent)
try:
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        json.dump(settings, stream, indent=2, ensure_ascii=False)
        stream.write('\n')
    os.replace(temporary, path)
finally:
    if os.path.exists(temporary):
        os.unlink(temporary)
print(('Updated' if changed else 'Verified') + f' Pi Ctrl-click settings: {path}')
PY
fi

# Persist the default CLI directory for future interactive shells. This cannot
# alter the parent shell running this script, so print an export below as well.
if [ "$UPDATE_SHELL" -eq 1 ] && [ "$BIN_DIR" = "$HOME/.local/bin" ]; then
    case "${SHELL:-}" in
        */zsh) RC_FILE="$HOME/.zshrc" ;;
        */bash) RC_FILE="$HOME/.bashrc" ;;
        *) RC_FILE="$HOME/.profile" ;;
    esac
    touch "$RC_FILE"
    if ! grep -Fq '# PageGuide CLI PATH' "$RC_FILE"; then
        {
            printf '\n# PageGuide CLI PATH\n'
            printf 'export PATH="$HOME/.local/bin:$PATH"\n'
        } >> "$RC_FILE"
        echo "Updated PATH in: $RC_FILE"
    else
        echo "PATH entry already present in: $RC_FILE"
    fi
fi

if [ "$INSTALL_HERDR" -eq 1 ]; then
    command -v herdr >/dev/null 2>&1 || {
        echo "setup.sh: Herdr 0.9.3+ is required for evidence overlays." >&2
        echo "Re-run with --no-herdr if you only need terminal and HTML output." >&2
        exit 1
    }
    HERDR_VERSION=$(herdr --version | awk '{print $NF}')
    python3 - "$HERDR_VERSION" <<'PY'
import sys
try:
    version = tuple(int(part) for part in sys.argv[1].split('.'))
except ValueError:
    raise SystemExit('setup.sh: could not parse the Herdr version: ' + sys.argv[1])
if version < (0, 9, 3):
    raise SystemExit('setup.sh: Herdr 0.9.3+ is required; found ' + sys.argv[1])
PY

    # Link enables local plugins by default. Do not pass --enabled: Herdr 0.9.3
    # advertises that flag but can reject the following path as an unknown option.
    herdr plugin link "$AGENT_SKILL_DIR"
    PLUGINS=$(herdr plugin list --plugin pageguide.evidence --json)
    printf '%s' "$PLUGINS" | grep -Fq 'pageguide.evidence' || {
        echo "setup.sh: Herdr did not report the pageguide.evidence plugin." >&2
        exit 1
    }
    printf '%s' "$PLUGINS" | grep -Fq '"enabled":true' || {
        echo "setup.sh: pageguide.evidence is installed but disabled." >&2
        echo "Run: herdr plugin enable pageguide.evidence" >&2
        exit 1
    }

    # Link handlers require Herdr mouse capture. The default is true; repair an
    # explicit false setting and ask the running server to reload its config.
    HERDR_CONFIG=${HERDR_CONFIG_PATH:-"$HOME/.config/herdr/config.toml"}
    if [ -f "$HERDR_CONFIG" ] && grep -Eq '^[[:space:]]*(ui\.)?mouse_capture[[:space:]]*=[[:space:]]*false([[:space:]]|$)' "$HERDR_CONFIG"; then
        python3 - "$HERDR_CONFIG" <<'PY'
from pathlib import Path
import re
import sys
path = Path(sys.argv[1])
text = path.read_text(encoding='utf-8')
text, count = re.subn(r'(?m)^(\s*(?:ui\.)?mouse_capture\s*=\s*)false(\s*(?:#.*)?)$', r'\1true\2', text)
if count != 1:
    raise SystemExit('setup.sh: expected one explicit mouse_capture = false setting')
path.write_text(text, encoding='utf-8')
PY
        echo "Enabled ui.mouse_capture in: $HERDR_CONFIG"
        herdr server reload-config >/dev/null 2>&1 || true
    fi

    # A newly updated client can remain attached to an older server binary.
    # Do not kill active panes automatically; report the required safe restart.
    HERDR_STATUS=$(herdr status 2>&1 || true)
    HERDR_CLIENT=$(printf '%s\n' "$HERDR_STATUS" | awk '/^client:/{section="client";next} /^server:/{section="server";next} section=="client" && $1=="version:" {print $2; exit}')
    HERDR_SERVER=$(printf '%s\n' "$HERDR_STATUS" | awk '/^server:/{section="server";next} /^update:/{section="update";next} section=="server" && $1=="version:" {print $2; exit}')
    if [ -n "$HERDR_CLIENT" ] && [ -n "$HERDR_SERVER" ] && [ "$HERDR_CLIENT" != "$HERDR_SERVER" ]; then
        HERDR_RESTART_REQUIRED=1
        echo "WARNING: Herdr client is $HERDR_CLIENT but the running server is $HERDR_SERVER." >&2
    fi
fi

# Smoke-test the launcher, renderer, snapshot writer, URL parser, hash/range
# validation, and plain evidence reader without leaving a test snapshot behind.
"$BIN_DIR/pageguide" --version
"$BIN_DIR/pageguide" guide "$SCRIPT_DIR/examples/terminal.log" \
    --annotations "$SCRIPT_DIR/examples/annotations.json" >/dev/null
SMOKE_DIR=$(mktemp -d)
XDG_STATE_HOME="$SMOKE_DIR/state" "$BIN_DIR/pageguide" cite \
    "$SCRIPT_DIR/examples/terminal.log" \
    --annotations "$SCRIPT_DIR/examples/annotations.json" --json > "$SMOKE_DIR/citations.json"
SMOKE_URL=$(python3 - "$SMOKE_DIR/citations.json" <<'PY'
import json
import sys
citations = json.load(open(sys.argv[1], encoding='utf-8'))
if not citations or not citations[0].get('url'):
    raise SystemExit('setup.sh: citation smoke test returned no URL')
print(citations[0]['url'])
PY
)
XDG_STATE_HOME="$SMOKE_DIR/state" python3 \
    "$AGENT_SKILL_DIR/scripts/herdr_integration.py" show "$SMOKE_URL" --plain >/dev/null

cat <<EOF

PageGuide setup complete.

For this terminal, run:
  export PATH="$BIN_DIR:\$PATH"

Then restart the agent and use:
  Codex:      \$pg walk me through path/to/file
  Pi:         /skill:pg walk me through path/to/file
  Claude Code: /pg walk me through path/to/file
EOF

if [ "$INSTALL_HERDR" -eq 1 ]; then
    cat <<'EOF'

Herdr evidence overlays are enabled. Run the agent inside Herdr, then hold Ctrl
and click a generated PageGuide citation (including on macOS). Pi must be fully
restarted after setup so its regular TUI and hyperlink settings take effect.

Verify with:
  herdr plugin list
  herdr plugin log list --plugin pageguide.evidence

If a click fails, follow docs/troubleshooting.md. CITATION_URL in examples is a
placeholder and must be replaced with the complete generated URL.
EOF
    if [ "$HERDR_RESTART_REQUIRED" -eq 1 ]; then
        cat <<'EOF'

ACTION REQUIRED: the running Herdr server is older than the client. When it is
safe to restart your Herdr server, run:
  herdr server stop
  herdr
Then confirm that the client and server versions match with: herdr status
EOF
    fi
fi

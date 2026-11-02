#!/bin/sh
# End-to-end PageGuide installation smoke test.
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
BIN_DIR=${PAGEGUIDE_BIN_DIR:-"$HOME/.local/bin"}
SKILL_DIR=${PAGEGUIDE_SKILL_DIR:-"$HOME/.agents/skills/pageguide"}
CHECK_HERDR=1
OPEN_HTML=0
OPEN_OVERLAY=0
RUN_UNITS=0
TMP_DIR=

cleanup() {
    if [ -n "$TMP_DIR" ]; then
        rm -rf "$TMP_DIR"
    fi
}
trap cleanup EXIT HUP INT TERM

usage() {
    cat <<'EOF'
Usage: ./test.sh [options]

Test the PageGuide installation with bundled example evidence.

Options:
  --open-html     Generate and open an offline HTML report
  --open-overlay  Directly open the test evidence in the focused Herdr pane
  --unit          Also run the Python unit tests
  --no-herdr      Skip Herdr plugin checks
  -h, --help      Show this help
EOF
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --open-html) OPEN_HTML=1 ;;
        --open-overlay) OPEN_OVERLAY=1 ;;
        --unit) RUN_UNITS=1 ;;
        --no-herdr) CHECK_HERDR=0 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "test.sh: unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

PAGEGUIDE="$BIN_DIR/pageguide"
SOURCE="$SCRIPT_DIR/examples/terminal.log"
NOTES="$SCRIPT_DIR/examples/annotations.json"
HELPER="$SKILL_DIR/scripts/herdr_integration.py"

[ -x "$PAGEGUIDE" ] || {
    echo "test.sh: PageGuide CLI is not installed at $PAGEGUIDE" >&2
    echo "Run ./setup.sh first." >&2
    exit 1
}
[ -f "$SKILL_DIR/SKILL.md" ] || {
    echo "test.sh: skill is missing at $SKILL_DIR" >&2
    exit 1
}
[ -f "$HELPER" ] || {
    echo "test.sh: evidence helper is missing at $HELPER" >&2
    exit 1
}

printf '%s\n' '=== CLI ==='
"$PAGEGUIDE" --version

printf '\n%s\n' '=== Annotated terminal guide ==='
"$PAGEGUIDE" guide "$SOURCE" --annotations "$NOTES"

TMP_DIR=$(mktemp -d)
CITATIONS="$TMP_DIR/citations.json"
# Use the normal state directory intentionally so the printed URL remains valid
# after this test exits and can be Ctrl-clicked in Herdr.
"$PAGEGUIDE" cite "$SOURCE" --annotations "$NOTES" --json > "$CITATIONS"
URL=$(python3 - "$CITATIONS" <<'PY'
import json
import sys
items = json.load(open(sys.argv[1], encoding='utf-8'))
if not items or not items[0].get('url'):
    raise SystemExit('test.sh: citation command returned no URL')
print(items[0]['url'])
PY
)
# Print terminal-specific forms of the same local snapshot regardless of which
# terminal launched this test.
EVIDENCE_PATH=${URL#*evidence/}
HTTPS_URL="https://pageguide.invalid/evidence/$EVIDENCE_PATH"
ITERM_URL="pageguide://evidence/$EVIDENCE_PATH"

printf '\n%s\n' '=== Plain evidence validation ==='
python3 "$HELPER" show "$URL" --plain

# Mark both test URLs explicitly with OSC 8 so terminals do not need to infer a
# hyperlink from text produced by an agent or multiplexer.
printf '\n%s\n' '=== WezTerm clickable evidence link (Shift-click) ==='
printf '\033]8;;%s\033\\%s\033]8;;\033\\\n' "$HTTPS_URL" "$HTTPS_URL"
printf '\n%s\n' '=== iTerm2 clickable evidence link (Cmd-click) ==='
printf '\033]8;;%s\033\\%s\033]8;;\033\\\n' "$ITERM_URL" "$ITERM_URL"

if [ "$CHECK_HERDR" -eq 1 ]; then
    command -v herdr >/dev/null 2>&1 || {
        echo "test.sh: Herdr is not installed; use --no-herdr for CLI-only testing." >&2
        exit 1
    }
    PLUGINS=$(herdr plugin list --plugin pageguide.evidence --json)
    printf '%s' "$PLUGINS" | grep -Fq 'pageguide.evidence' || {
        echo "test.sh: pageguide.evidence is not registered." >&2
        exit 1
    }
    printf '%s' "$PLUGINS" | grep -Fq '"enabled":true' || {
        echo "test.sh: pageguide.evidence is disabled." >&2
        exit 1
    }
    printf '\n%s\n' '=== Herdr status ==='
    herdr status
fi

if [ "$OPEN_HTML" -eq 1 ]; then
    REPORT="$TMP_DIR/pageguide-test.html"
    "$PAGEGUIDE" view "$SOURCE" --annotations "$NOTES" -o "$REPORT" --open
    echo "Temporary HTML report: $REPORT"
    echo "The report is removed when this script exits."
fi

if [ "$OPEN_OVERLAY" -eq 1 ]; then
    [ "$CHECK_HERDR" -eq 1 ] || {
        echo "test.sh: --open-overlay cannot be combined with --no-herdr." >&2
        exit 2
    }
    [ "${HERDR_ENV:-}" = 1 ] && [ -n "${HERDR_PANE_ID:-}" ] || {
        echo "test.sh: --open-overlay must run inside a Herdr pane." >&2
        exit 1
    }
    python3 "$HELPER" open "$URL" --target-pane "$HERDR_PANE_ID"
fi

if [ "$RUN_UNITS" -eq 1 ]; then
    printf '\n%s\n' '=== Unit tests ==='
    python3 -m unittest discover -s "$SCRIPT_DIR/tests" -p 'test_*.py' -v
fi

cat <<EOF

=== Manual evidence-link test ===

  WezTerm: Shift-click this explicit link (opens evidence in a new tab)
    $HTTPS_URL

  iTerm2:  Cmd-click this explicit link (opens evidence in a new window)
    $ITERM_URL

  Herdr:   Ctrl-click the HTTPS URL (opens the evidence overlay)
    $HTTPS_URL

  Any terminal: copy either URL, then run:
    pg open '$URL'

If a Herdr overlay does not appear, run:
  herdr plugin log list --plugin pageguide.evidence

Agent prompts:
  Codex:       \$pg explain $SOURCE with evidence citations
  Pi:          /skill:pg explain $SOURCE with evidence citations
  Claude Code: /pg explain $SOURCE with evidence citations

PageGuide smoke test passed.
EOF

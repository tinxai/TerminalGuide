#!/bin/sh
# Reproduce the PageGuide Apple Numbers lowest-revenue demo end to end.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PAGEGUIDE="$ROOT/skills/pageguide/scripts/pageguide.py"
RUN_DIR=${PAGEGUIDE_NUMBERS_DEMO_DIR:-"$ROOT/pageguide-output/numbers-lowest-revenue-demo"}
ARTIFACT=${1:-"$RUN_DIR/PageGuide-Numbers-Lowest-Revenue.numbers"}
RESULT="$RUN_DIR/result.json"

USER_INPUT='$pg build out the table, identify the lowest revenue by highlighting it and display it in the terminal as well for me'

mkdir -p "$RUN_DIR"

printf '%s\n' '=== USER INPUT ==='
printf '%s\n' "$USER_INPUT"
printf '\n%s\n' '=== AGENT ACTION ==='
printf '%s\n' "Creating an Apple Numbers workbook, checking the lowest revenue, highlighting that row, and saving terminal evidence."

python3 "$PAGEGUIDE" numbers demo \
  --select lowest \
  --cite \
  --screenshot \
  --force \
  -o "$ARTIFACT" \
  --json > "$RESULT"

printf '\n%s\n' '=== AGENT ANSWER ==='
python3 - "$RESULT" <<'PY'
import json
import sys
result = json.load(open(sys.argv[1], encoding='utf-8'))
print(f"{result['answer']} has the lowest revenue at ${result['value']:.2f}.")
print(f"Apple Numbers highlights and selects {result['highlighted_range']} in yellow.")
PY

EVIDENCE_URL=$(python3 - "$RESULT" <<'PY'
import json
import sys
result = json.load(open(sys.argv[1], encoding='utf-8'))
citations = result.get('citations') or []
if not citations:
    raise SystemExit('The Numbers demo did not return terminal evidence.')
print(citations[0]['url'])
PY
)

printf '\n%s\n' '=== ARTIFACT ==='
printf '%s\n' "$ARTIFACT"
printf '\n%s\n' '=== TERMINAL EVIDENCE ==='
# OSC 8 keeps the complete local citation clickable in compatible terminals.
printf '\033]8;;%s\033\\%s\033]8;;\033\\\n' "$EVIDENCE_URL" "$EVIDENCE_URL"
printf '%s\n' "Open manually with: pg open '$EVIDENCE_URL'"
printf '%s\n' 'The evidence opens with the captured Numbers window; press D for checked text details.'
printf '\n%s\n' '=== REPRODUCE ==='
printf '%s\n' "$0"

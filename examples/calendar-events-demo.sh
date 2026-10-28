#!/bin/sh
# Reproduce the PageGuide Apple Calendar demo with text and screenshot evidence.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PAGEGUIDE="$ROOT/skills/pageguide/scripts/pageguide.py"
RUN_DIR=${PAGEGUIDE_CALENDAR_DEMO_DIR:-"$ROOT/pageguide-output/calendar-events-demo"}
RESULT="$RUN_DIR/result.json"
USER_INPUT='$pg connect to Calendar, create 10 private events, and show both screenshot and text evidence in the terminal'

mkdir -p "$RUN_DIR"
printf '%s\n' '=== USER INPUT ==='
printf '%s\n' "$USER_INPUT"
printf '\n%s\n' '=== AGENT ACTION ==='
printf '%s\n' 'Creating ten managed private events with no attendees or alerts, then capturing Calendar and normal PageGuide text evidence.'

python3 "$PAGEGUIDE" calendar demo \
  --cite \
  --screenshot \
  --force \
  --json > "$RESULT"

python3 - "$RESULT" <<'PY'
import json
import sys
result = json.load(open(sys.argv[1], encoding='utf-8'))
text = result['citations']
images = result['screenshot_citations']
print('\n=== AGENT ANSWER ===')
print(f"Created and verified {result['event_count']} events in the {result['calendar']} calendar.")
print('No attendees or alerts were added.')
print('\n=== TEXT EVIDENCE — NORMAL PAGEGUIDE WORKSPACE ===')
for event, citation in zip(result['events'], text):
    print(f"{event['index']:02d}. {event['title']}: {citation['url']}")
print('\n=== SCREENSHOT EVIDENCE — NATIVE CALENDAR WINDOW ===')
for event, citation in zip(result['events'], images):
    print(f"{event['index']:02d}. {event['title']}: {citation['url']}")
print('\nCtrl-click a text link for the normal PageGuide workspace or a screenshot link for the native app view.')
print('Press D in screenshot evidence for checked details; N/P moves between events.')
PY

printf '\n%s\n' '=== ARTIFACT ==='
printf '%s\n' 'Apple Calendar: PageGuide Demo'
printf '%s\n' "Machine-readable result: $RESULT"
printf '\n%s\n' '=== REPRODUCE ==='
printf '%s\n' "$0"

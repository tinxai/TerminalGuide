#!/usr/bin/env bash
# Remote Progress Tracker MCP -> native macOS window -> PageGuide screenshot evidence.
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
command -v pi >/dev/null 2>&1 || { echo "pi is required." >&2; exit 2; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
CREATE_JSONL="$TMP/progress-create.jsonl"
COMPLETE_JSONL="$TMP/progress-complete.jsonl"
COMBINED_JSONL="$TMP/progress-all.jsonl"
SCREENSHOT="$TMP/progress-tracker.png"
PROJECT=${PAGEGUIDE_PROGRESS_TEST_PROJECT:-"PageGuide MCP Tests"}
TITLE="PageGuide MCP smoke test $(date -u +%Y%m%dT%H%M%SZ)"
APP=${PAGEGUIDE_PROGRESS_APP:-}
if [[ -z "$APP" ]]; then
  APP=$(mdfind 'kMDItemContentType == "com.apple.application-bundle" && kMDItemDisplayName == "Progress Tracker"' | head -n 1)
fi
[[ -n "$APP" ]] || { echo "Progress Tracker.app was not found; set PAGEGUIDE_PROGRESS_APP." >&2; exit 2; }
PI=(pi -p --mode json --no-session --thinking low)
if [[ -n "${PAGEGUIDE_PI_MODEL:-}" ]]; then PI+=(--model "$PAGEGUIDE_PI_MODEL"); fi

# Check before creating a task so permission failures do not leave test data behind.
python3 examples/mcp/capture_macos_window.py --check

CREATE_PROMPT=$(cat <<EOF
Run exactly this Progress Tracker MCP test setup:
1. Add one High-priority task titled "$TITLE" in project "$PROJECT" with notes "Disposable PageGuide MCP screenshot integration test."
2. List open tasks in project "$PROJECT" and verify the exact returned ID is present and open.
Do not complete, modify, or delete any task. End after the list call succeeds.
EOF
)

"${PI[@]}" \
  --tools 'mcp__progress_tracker__add_task,mcp__progress_tracker__list_tasks' \
  --system-prompt 'You are a deterministic MCP integration-test runner. Follow the requested tool sequence exactly and do not substitute tools.' \
  "$CREATE_PROMPT" > "$CREATE_JSONL"

TASK_ID=$(python3 - "$CREATE_JSONL" "$TITLE" "$PROJECT" <<'PY'
import sys
sys.path.insert(0, 'examples/mcp')
import remote_evidence as evidence
results=evidence.tool_results(sys.argv[1])
added=evidence.json_content(evidence.require(results,'mcp__progress_tracker__add_task')).get('task',{})
listed=evidence.json_content(evidence.require(results,'mcp__progress_tracker__list_tasks')).get('tasks',[])
if (added.get('title')!=sys.argv[2] or added.get('project')!=sys.argv[3]
        or added.get('isCompleted') or not any(t.get('id')==added.get('id') and not t.get('isCompleted') for t in listed)):
    raise SystemExit('Progress Tracker did not create and list the open test task.')
print(added['id'])
PY
)

# The native app reloads its on-disk task store every second.
sleep 2
python3 examples/mcp/capture_macos_window.py \
  --app "$APP" --owner "Progress Tracker" --output "$SCREENSHOT"

COMPLETE_PROMPT=$(cat <<EOF
Run exactly this Progress Tracker MCP test cleanup:
1. Complete task ID "$TASK_ID".
2. List all tasks in project "$PROJECT" and verify that exact ID is completed.
Do not modify or delete any other task. End after the list call succeeds.
EOF
)

"${PI[@]}" \
  --tools 'mcp__progress_tracker__complete_task,mcp__progress_tracker__list_tasks' \
  --system-prompt 'You are a deterministic MCP integration-test runner. Follow the requested tool sequence exactly and do not substitute tools.' \
  "$COMPLETE_PROMPT" > "$COMPLETE_JSONL"

cat "$CREATE_JSONL" "$COMPLETE_JSONL" > "$COMBINED_JSONL"
python3 examples/mcp/remote_evidence.py progress-tracker "$COMBINED_JSONL" \
  --title "$TITLE" --project "$PROJECT" --screenshot "$SCREENSHOT"

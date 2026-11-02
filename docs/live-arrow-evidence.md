# Live on-screen arrows and PageGuide evidence

PageGuide integrates with [big-arrow-on-the-screen](https://github.com/franzenzenhofer/big-arrow-on-the-screen) (`bigarrow`) to point at application controls and save evidence containing the actual arrow the user saw.

## What is implemented

There are three separate entry points:

| Need | Entry point | Behavior |
| --- | --- | --- |
| Guide a user through controls | MCP `live_arrow_guide` / Python `run_live_arrow_guide()` | Shows one live arrow at a time; clicking its target advances to the next step. |
| Show a short action/result overlay | Python `show_bigarrow()` | Shows an orange action or green confirmation overlay at verified screen coordinates. |
| Save the real arrow as evidence | Python `ActionTrajectory.observe_overlay()` | Captures a screenshot that already contains the overlay, saves its crop, and returns PageGuide citations. |

**These are not automatically chained together.** The live guide returns click events, not screenshot citations. An adapter must capture the overlay while it is visible and call `observe_overlay()` to persist it. Native demo tools currently use ordinary screenshot annotations; selecting `guide_path: "manual"` does not itself start the live `bigarrow` process.

## Requirements

Run the desktop feature on the Mac where the target application is visible:

- Install `bigarrow` **0.5.1 or newer**, following its upstream installation instructions. Confirm `bigarrow` is on the MCP host's `PATH`.
- Grant **Accessibility** permission to the terminal/MCP host for target discovery and click monitoring.
- Grant **Screen Recording** permission for screenshot evidence. App automation may also request macOS Automation permissions.
- Install/open the application and inspect the target window before starting.
- For MCP, use a Python environment containing `mcp` (the repository's native test harness pins `mcp==1.30.0`).

Do not assume a remote/Linux agent's desktop is the user's Mac. The server and capture adapter must run where the application and overlay are displayed.

## Currently supported applications

### Built-in native application evidence demos

These are the apps listed by `native_apps_test_info` in the native MCP server. They have toy-task/evidence adapters, **not complete live-arrow recipes for every app control**.

| Application | MCP demo tool | Demo scope | Test script |
| --- | --- | --- | --- |
| Weather | `weather_demo` | Search for San Francisco | `test-weather-mcp-evidence.sh` |
| Stickies | `stickies_demo` | Create a local demo note | `test-stickies-mcp-evidence.sh` |
| QuickTime Player | `quicktime_demo` (also `quicktime_player_demo`) | Open a generated one-second WAV | `test-quicktime-mcp-evidence.sh` |
| Notes | `notes_demo` (also `note_demo`) | Create a local demo note | `test-notes-mcp-evidence.sh` |
| Chess | `chess_demo` | Open Chess for a toy task | `test-chess-mcp-evidence.sh` |
| Voice Memos | `voice_memos_demo` (also `voice_memo_demo`) | Open the app without recording | `test-voice-memos-mcp-evidence.sh` |
| CapCut | `capcut_demo` | Open without importing, editing, exporting, signing in, or publishing | `test-capcut-mcp-evidence.sh` |

Voice Memos and CapCut require `allow_private_window: true` after reviewing the window: existing item names may appear in screenshots. Review other apps for private content too, particularly Notes.

Numbers and Calendar have separate evidence demos in `examples/mcp/numbers_calendar_server.py` (`numbers_demo`, `calendar_demo`), tested by `test-numbers-mcp-evidence.sh` and `test-calendar-mcp-evidence.sh`. These tools do not automatically run live arrows or save real overlay captures.

### Generic live-arrow targeting

`live_arrow_guide` is not restricted to the demo app list. It accepts an application plus either:

- an accessible element name, optionally a role; or
- verified global `screen_bounds`.

Other apps can work when `bigarrow` can resolve their controls or verified screen coordinates are supplied. That is a generic capability, **not a claim that every app or workflow has been tested**. Browser/Figma/tldraw evidence examples elsewhere in the repository do not imply built-in native live-arrow support.

## First attempt: one small step

Start with one visible control in one named window, not a whole multi-step task.
Use this prompt after connecting the native MCP server:

```text
/pageguide Show me step by step how to open the Cell formatting tab in Numbers,
in Budget.numbers. Discover the actual accessible control, then call
live_arrow_guide on my Mac for that one target. Let me click it myself.
Do not perform the action for me. If the tool, app target, or bigarrow is
unavailable, report the exact missing requirement instead of claiming success.
```

The control/window must actually exist on your machine. Once the one-step guide
works, add more verified targets in execution order.

### Troubleshooting a guide that does not start

- **Only annotated screenshots appear:** manual demo mode does not launch live
  arrows. Explicitly call `live_arrow_guide`.
- **Tool missing:** register `examples/mcp/native_apps_server.py` with the MCP
  client and refresh tool discovery; the skill alone does not run an MCP server.
- **No overlay:** check `bigarrow` on the host's `PATH`, Accessibility permission,
  and that the host is the Mac displaying the application, not a remote server.
- **Wrong target:** re-discover the exact accessible name/role, use the current
  window/document title, and avoid stale coordinates.
- **Stops after a click:** inspect `dismissed_reason`; only clicking the target
  advances, not clicking the arrow sign/shaft.
- **MCP timeout:** allow enough client timeout for the per-step click waits.
- **Evidence lacks the arrow:** capture the screen while the overlay is visible;
  ordinary demo screenshot annotations are not captures of the real overlay.

If it still fails, report the prompt, tool arguments, exact error/result (including
`dismissed_reason`), macOS and `bigarrow` versions, MCP host location, and whether
an arrow appeared. Do not include private screenshots without reviewing them.

## For users: ask the agent to guide, not click

Example request:

> Show me how to use the Cell tab in Numbers. Run a live arrow guide on my Mac, point at one verified control at a time, and let me click. Save evidence containing the real arrow while it is visible. Do not change or publish anything on my behalf.

The agent should discover the actual control name/role first, identify the correct document window, then use the MCP tool or Python helper below. Names vary by app version and language; the example target is not a universal selector.

Click the highlighted **target control** to advance. Closing the arrow, clicking its sign/shaft, timing out, or losing the target interrupts the sequence rather than marking it completed. The guide does not click controls for the user.

To inspect existing native demo evidence from the repository root:

```sh
# Performs a local toy action and captures annotated before/after evidence.
./test-weather-mcp-evidence.sh

# Opens the app and records a manual guide target; does NOT launch live arrows.
PAGEGUIDE_GUIDE_PATH=manual ./test-weather-mcp-evidence.sh
```

Open the returned PageGuide citation in your configured evidence viewer. Ordinary screenshot evidence supports **C** for crop/full, **O** for original, and **D** for observation details. Real-overlay evidence stores only the overlay crop, not the entire original display.

## For agents: instantiate through MCP

### 1. Start/register the native server

Configure your MCP client to launch this stdio process using absolute paths:

```json
{
  "mcpServers": {
    "pageguide-native-apps": {
      "command": "/absolute/path/to/venv/bin/python",
      "args": ["/absolute/path/to/pageguide_terminal/examples/mcp/native_apps_server.py"]
    }
  }
}
```

The client-specific configuration wrapper may differ. The implementation is `examples/mcp/native_apps_server.py`; the tool is `live_arrow_guide`.

For a standalone MCP environment:

```sh
python3 -m venv "$HOME/.local/share/pageguide-mcp-venv"
"$HOME/.local/share/pageguide-mcp-venv/bin/python" -m pip install 'mcp==1.30.0'
```

### 2. Discover tools and targets

Call `native_apps_test_info` to inspect the demo app list without opening an app. Separately discover live control names/roles using the application's Accessibility/native tools. Never invent target coordinates from an unrelated screenshot.

### 3. Call `live_arrow_guide`

Example arguments, after verifying this element exists:

```json
{
  "application": "Numbers",
  "window": "Budget.numbers",
  "duration": 300,
  "steps": [
    {
      "id": "open-cell-tab",
      "label": "Open the Cell tab",
      "action": "Click Cell to inspect the cell formatting options.",
      "target": {
        "name": "Cell",
        "role": "AXRadioButton",
        "source": "accessibility"
      }
    }
  ]
}
```

Use the actual window title. The server adds the application/window to each target unless already supplied. For semantic targets, the command uses `--element`, `--app`, `--role`, and `--follow`. A window identifies the exact file when several documents are open.

Coordinate fallback:

```json
{
  "target": {
    "application": "Numbers",
    "screen_bounds": [100, 200, 120, 30],
    "source": "checked-coordinates"
  }
}
```

Those numbers are illustrative: replace them with verified bounds. `screen_bounds` means **global top-left logical points**, not screenshot pixels or normalized fractions.

The server accepts 1–64 ordered steps. `duration` is the per-arrow duration. The call blocks while monitoring clicks; configure the MCP client timeout to accommodate the walkthrough. Inspect `completed`, `status`, and each event's `dismissed_reason`; interruption is not completion.

## For adapter authors: instantiate in Python

Run from the repository root, or replace the relative import path with an absolute path:

```python
import sys
sys.path.insert(0, "skills/pageguide/scripts")

from mcp_step_evidence import run_live_arrow_guide

steps = [{
    "id": "cell-tab",
    "label": "Open Cell",
    "action": "Click the Cell tab.",
    "target": {
        "application": "Numbers",
        "window": "Budget.numbers",
        "name": "Cell",
        "role": "AXRadioButton",
        "source": "accessibility",
    },
}]
result = run_live_arrow_guide(steps, duration=300)
print(result)
```

For a short non-click-monitoring overlay, import `show_bigarrow` and pass a step containing verified `target.screen_bounds`:

```python
from mcp_step_evidence import show_bigarrow

# Supply a real step with verified global screen bounds.
show_bigarrow(step, purpose="action", duration=8)       # orange
show_bigarrow(step, purpose="confirmation", duration=8) # green
```

Confirmation uses `result_target` if provided, otherwise `target`. If the executable or valid screen bounds are unavailable, report the live overlay as unavailable rather than claiming it was shown.

## Save evidence containing the actual on-screen arrow

`observe_overlay()` does not launch an arrow or locate it. Your adapter must:

1. Show a real overlay, for example with `bigarrow point --style box` and its JSON output enabled.
2. Capture the screen **while the overlay is still visible**. A window-only capture can omit the separate overlay window; confirm the pixels contain it.
3. Determine the target rectangle and the union of the overlay's `sign` and `target` rectangles.
4. Map those rectangles into the screenshot's coordinate space. Account for Retina scaling, display origins, and any capture crop.
5. Call `observe_overlay()` before dismissing the overlay.

Do not wait until a blocking click-to-advance call returns to take the screenshot: by then the arrow may have disappeared. Coordinate capture through your adapter while the overlay is up; the existing `on_step` callback runs after each arrow process returns, so it is not a pre-dismiss capture hook.

Python integration template (the capture and rectangle discovery are adapter responsibilities):

```python
from mcp_step_evidence import ActionTrajectory

# capture_png must return a PNG file path containing the currently visible overlay.
trajectory = ActionTrajectory(
    application="Numbers",
    capture=capture_png,
    task="Explain cell formatting",
    guide_path="manual",
)

# Both dictionaries use x/y/width/height in CAPTURE PIXELS, not screen points.
# Populate them from verified overlay geometry mapped into the screenshot.
step = trajectory.observe_overlay(
    step_id="cell-tab",
    label="Open the Cell tab",
    action="Click Cell.",
    observation="The real on-screen arrow points at the Cell tab.",
    target_region=target_rect_pixels,
    overlay_region=overlay_union_rect_pixels,
    target={
        "application": "Numbers",
        "name": "Cell",
        "role": "AXRadioButton",
        "source": "accessibility",
    },
)

print(step["text_evidence"])
print(step["screenshot_evidence"])
trajectory.write_manifest("pageguide-output/cell-guide.json")
```

The saved visual evidence is the real overlay crop, with its original text/color and no synthetic redraw. This keeps the citation payload small. Keep any full-screen original separately if your workflow requires it. The observation records what was shown; it does not prove that the user clicked or that an application change succeeded. Verify changed app state separately.

## File map: where to look or extend

| File | Responsibility |
| --- | --- |
| `skills/pageguide/scripts/mcp_step_evidence.py` | Core implementation: `live_bigarrow_command`, `run_live_arrow_guide`, `show_bigarrow`, `ActionTrajectory`, `observe_overlay`, `save_overlay_step`. Start here for Python integration. |
| `examples/mcp/native_apps_server.py` | MCP entry point, `live_arrow_guide`, argument normalization, and native demo tools. Start here for MCP integration. |
| `examples/mcp/native_apps_client.py` | Real stdio MCP connection/tool-call example for the native demos. |
| `skills/pageguide/scripts/native_app_evidence.py` | `APP_CONFIG`, native toy actions, screenshot capture, manual/automatic demo trajectories. Extend here for another built-in demo app. |
| `skills/pageguide/scripts/macos_screenshot.py` | Native capture helpers; check that your chosen capture includes the overlay. |
| `examples/mcp/numbers_calendar_server.py` | Separate Numbers/Calendar evidence demos. |
| `skills/pageguide/references/mcp-apps.md` | Agent workflow and evidence contracts. |
| `tests/test_mcp_step_evidence.py` | Unit tests for commands, click sequencing/interruption, and exact overlay crop persistence. |
| `test-native-apps-mcp-evidence.sh` | Environment setup and native demo test runner. |

## Verification and limits

Run the core unit tests from the repository root:

```sh
python3 -m unittest discover -s tests -p 'test_mcp_step_evidence.py' -v
```

All 19 passed during the documentation review. They test command construction and screenshot processing with fixtures/mocked runners, not a live macOS desktop. A real installation still needs a Mac smoke test for Accessibility targeting, click-to-advance behavior, capture permissions, and an evidence crop containing the actual arrow.

Always explain destructive or irreversible actions before pointing at them. A live arrow is guidance, not authorization for the agent to execute a risky operation. Never include private screenshots without the user's approval.

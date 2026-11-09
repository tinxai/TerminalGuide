# Standard MCP + PageGuide evidence

These examples provide real local MCP servers over stdio and return evidence in
PageGuide's existing Web Evidence interface.

## tldraw MCP evidence test

Run the primary end-to-end test from the repository root:

```sh
./tests/test-mcp.sh
```

The coding-agent side connects to `pageguide-tldraw` over MCP and calls
`create_evidence_flow`. The tool opens an isolated tldraw canvas and creates two
rectangles labelled **Coding Agent** and **PageGuide Evidence**, connected by an
arrow. It independently verifies tldraw's five rendered shape records, labels,
and positions, then returns an annotated screenshot citation. PageGuide embeds
both original and annotated images so Ctrl-click opens the normal Web Evidence
panel after the MCP server and browser exit.

The test is visible by default. Use
`PAGEGUIDE_MCP_HEADLESS=1 ./tests/test-mcp.sh` for headless execution. It performs no
sign-in, sharing, or publication.

### Animated (GIF) evidence

```sh
./tests/test-mcp-gif.sh
```

Same verified flow, but the evidence is the whole build rather than a single
still: `create_evidence_flow` records one frame per draw-and-verify step and
returns an animated citation. Ctrl-clicking it in Herdr replays the build in the
Web Evidence pane (**Space** play/pause, **←/→** step frames, **[ ]** speed), and
a shareable `build.gif` is written beside the run under
`pageguide-output/mcp-tldraw/<id>/`. The frames are embedded in the local
snapshot, so the animation survives the browser and output folder being removed.
Everything stays local — no sign-in, sharing, or publication. The script adds
Pillow to the venv for fast, high-quality GIF assembly; the encoder falls back to
a pure-Python writer when Pillow is absent. `PAGEGUIDE_MCP_HEADLESS=1` runs it
headless.

Register the tldraw server with Pi after running the test:

```sh
pi mcp add pageguide-tldraw \
  --exposure direct \
  --description "Create a verified tldraw diagram and return PageGuide screenshot evidence" \
  -- "$HOME/.local/share/pageguide-mcp-venv/bin/python" \
  "$PWD/examples/mcp/tldraw_server.py"
pi mcp list
```

Run `/reload` and `/mcp` in Pi, then ask it to call `create_evidence_flow` with
`headed: true`.

## Interactive diagram test cases

Run the tldraw-to-terminal architecture pipeline from the repository root:

```sh
./tests/test-pageguide-diagrams.sh              # architecture pipeline (default)
./tests/test-pageguide-diagrams.sh architecture # same explicit case
./tests/test-pageguide-diagrams.sh source       # terminal-only architecture
./tests/test-pageguide-diagrams.sh smoke        # small two-node tldraw conversion
./tests/test-pageguide-diagrams.sh all          # all three cases
```

The main architecture case first reads the current PageGuide CLI, workspace
model, snapshot store, citation resolver, and terminal viewer implementation.
Through the local MCP server, tldraw then draws the resulting five-node,
five-edge architecture and verifies every rendered rectangle, label, arrow, and
build frame. The exact same graph is saved as a source-linked PageGuide workspace
whose interactive diagram opens first in the terminal. Ctrl-click its citation,
use the arrow keys to select nodes, Enter to open exact source, `G` to switch
between diagram and source, and `L` to toggle the diagram outline. Every tldraw
label is checked to fit completely inside a rectangle. The browser animation and
shareable GIF play once and remain on the completed final drawing; press or click
`U Replay` in PageGuide to watch the terminal animation again. These
tests save only local artifacts and do not sign in, share, or publish a tldraw
document.

## Remote Figma and Progress Tracker tests

These tests use Pi's configured remote MCP connections and then convert the
completed MCP tool results into persistent PageGuide evidence:

```sh
./tests/test-figma-mcp-evidence.sh
./tests/test-progress-tracker-mcp-evidence.sh
```

The Figma test creates a disposable two-node FigJam flow, reads it back, downloads
Figma's rendered PNG, and returns a PageGuide Web Evidence citation. Set
`FIGMA_PLAN_KEY=team::...` when the authenticated account has multiple plans.
The Progress Tracker test creates one uniquely named high-priority task in the
`PageGuide MCP Tests` project, reads the same open ID back, opens the native
macOS app, captures its real application window, then completes and verifies the
task before returning a PageGuide screenshot-evidence citation. Override the
project with `PAGEGUIDE_PROGRESS_TEST_PROJECT` or the app bundle with
`PAGEGUIDE_PROGRESS_APP`. macOS Screen Recording permission is required for the
terminal or Herdr process; the script checks this before creating test data.
Neither script records OAuth credentials or bearer tokens; Pi resolves its
existing MCP authentication. Native MCP application runs accept a screenshot
artifact through `remote_evidence.py --screenshot FILE`; the resulting citation
opens the real app window in PageGuide's visual evidence pane, with **D** toggling
the verified tool-result details. `capture_macos_window.py` captures obscured
windows by ID and does not require PyObjC:

```sh
python3 examples/mcp/capture_macos_window.py \
  --app '/Applications/Progress Tracker.app' \
  --owner 'Progress Tracker' \
  --output /tmp/progress-tracker.png
```

Both scripts use an ephemeral Pi session and remove
the raw tool-event log after evidence extraction. Set `PAGEGUIDE_PI_MODEL` to
select a specific Pi model.

## Numbers and Calendar MCP evidence tests

The local `pageguide-numbers-calendar` stdio server exposes toy workbook and
private-event tools. Both return separate normal text and screenshot citations,
plus an ordered `steps` list. Every step has highlighted Action/Observed text
lines and a screenshot with a bright border around the relevant app title, table
row, button, calendar region or verified result. Each opens on its focused crop.
**C** toggles crop/full,
**O** compares the untouched screenshot, and **D** shows the observation:

```sh
./tests/test-numbers-mcp-evidence.sh
./tests/test-calendar-mcp-evidence.sh
```

Numbers highlights the lowest-revenue row. Calendar replaces only its ten managed
`PageGuide Demo Event` entries and adds no attendees or alerts.

## Native macOS app evidence tests

See [Live on-screen arrows and evidence](../../docs/live-arrow-evidence.md) for
setup, supported applications, MCP/Python entry points, and capturing the real
overlay. Demo screenshot annotations and live `bigarrow` overlays are separate:
manual demo mode does not automatically launch live arrows.

`native_apps_server.py` exposes standard MCP tools for the supported native apps.
Every tool performs a small local toy task and returns final text/screenshot
citations plus three inspectable stages: MCP connection, the relevant app control
or content, and final verification. Every stage highlights its Action/Observed
text lines and has a screenshot with a bright target rectangle that opens on
a focused crop; **C** toggles crop/full, **O** shows the untouched original, and
**N/P** moves through evidence.

```sh
# Automatic: performs the toy action and records every before/after frame.
./tests/test-weather-mcp-evidence.sh

# Manual: records a guide target without performing the toy action or launching live arrows.
PAGEGUIDE_GUIDE_PATH=manual ./tests/test-weather-mcp-evidence.sh

./tests/test-stickies-mcp-evidence.sh
./tests/test-quicktime-mcp-evidence.sh
PAGEGUIDE_ALLOW_PRIVATE_APP_SCREENSHOT=1 ./tests/test-voice-memos-mcp-evidence.sh
PAGEGUIDE_ALLOW_PRIVATE_APP_SCREENSHOT=1 ./tests/test-capcut-mcp-evidence.sh
```

Voice Memos is opened without recording. CapCut is opened without importing,
editing, exporting, signing in or publishing. Stickies creates a local-only note,
QuickTime opens a generated one-second WAV, and Weather searches for San Francisco.
The private-window gate exists because Voice Memos and CapCut can display existing
item names. The server uses MCP over stdio and neither sends screenshots nor app
data over the network.

For an on-screen click-to-advance walkthrough, call `live_arrow_guide` with an
application and ordered steps. Each target can use an accessible `name`/`role` or
`screen_bounds`. The tool blocks while `bigarrow` watches the click, then shows the
next arrow immediately; `bigarrow` 0.5.1+ and Accessibility permission are required.

Register the server with Pi using the MCP Python environment:

```sh
pi mcp add pageguide-native-apps --exposure direct -- \
  "$HOME/.local/share/pageguide-mcp-venv/bin/python" \
  "$PWD/examples/mcp/native_apps_server.py"
```

## Scratch MCP evidence test

This example provides a real local MCP server over stdio. Its
`open_scratch_editor` tool opens Scratch's visible **Create** link in an isolated
browser, verifies the resulting editor URL and visible **Code** tab, and returns
PageGuide screenshot citations.

Unlike `examples/webmcp`, the action is invoked through the standard Model
Context Protocol. It does not register a browser-native WebMCP tool. Playwright
is an implementation detail inside the MCP server and independently verifies the
visible result. No login, upload, publishing, or account changes are performed.

## One-command test

From the repository root:

```sh
./tests/test-pageguide-mcp-scratch.sh
```

This creates or reuses `~/.local/share/pageguide-mcp-venv`, installs pinned MCP
and Playwright dependencies, checks real MCP initialization/tool discovery/tool
calling, performs the Scratch demonstration, and prints Ctrl-clickable PageGuide
citations. Chromium is visible by default. For headless operation:

```sh
PAGEGUIDE_MCP_HEADLESS=1 ./tests/test-pageguide-mcp-scratch.sh
```

## Add the server to Pi

After running the setup script:

```sh
pi mcp add pageguide-scratch \
  --exposure direct \
  --description "Open Scratch and return verified PageGuide evidence" \
  -- "$HOME/.local/share/pageguide-mcp-venv/bin/python" \
  "$PWD/examples/mcp/scratch_server.py"
pi mcp list
```

Run `/reload` in Pi after changing MCP configuration outside the session. Use
`/mcp` to inspect the server and its two tools:

- `scratch_test_info`: protocol/behavior metadata; does not open a browser.
- `open_scratch_editor`: performs and verifies the isolated browser task.

Ask the agent to call `open_scratch_editor` with `headed: true` when you want to
watch. Ctrl-click the evidence URL in the tool result to open PageGuide's Web
Evidence panel.

This command writes user-level Pi configuration to `~/.pi/agent/mcp.json`; add
`-l` after `add` if you prefer trusted-project configuration in `.pi/mcp.json`.
Other MCP clients can use the same executable and arguments in their own MCP
configuration format.
The server writes artifacts under `pageguide-output/mcp-scratch/`; citations are
saved separately in PageGuide's local snapshot store and survive server exit.

## Manual protocol checks

```sh
MCP_PY="$HOME/.local/share/pageguide-mcp-venv/bin/python"
"$MCP_PY" examples/mcp/scratch_client.py --info-only
"$MCP_PY" examples/mcp/scratch_client.py --headed
```

The client starts the server as a subprocess and communicates only through the
MCP stdio transport. Server stdout is reserved for protocol messages; all user
output comes from the client.

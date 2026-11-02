# Scratch + native WebMCP evidence test

Task: find Scratch's **Create** link, open its editor, and save screenshot/text
evidence that opens in PageGuide's web evidence pane.

This uses the browser's native WebMCP API, **not a Playwright MCP server**.
Playwright starts the browser, transports JavaScript calls, verifies the resulting
UI and captures evidence. The navigation action itself is executed through a
registered WebMCP tool. No external MCP server or model API key is needed.

## One-command setup and test

From the repository root, run:

```sh
./tests/test-web-mcp-scratch.sh
```

The script creates or reuses the isolated environment below, installs Chromium,
runs the offline regression checks, opens the visible local-adapter demonstration,
and prints the resulting PageGuide citation URLs. Run it inside Herdr so those
URLs can be Ctrl-clicked. Set `PAGEGUIDE_WEBMCP_HEADLESS=1` to suppress the visible
browser.

## Install in a separate environment

From the repository root:

```sh
python3 -m venv "$HOME/.local/share/pageguide-webmcp-venv"
"$HOME/.local/share/pageguide-webmcp-venv/bin/python" -m pip install playwright==1.60.0
PLAYWRIGHT_SKIP_BROWSER_GC=1 "$HOME/.local/share/pageguide-webmcp-venv/bin/python" -m playwright install chromium
```

Linux may need Chromium system libraries; use Playwright's documented system
setup if browser launch reports missing libraries. This environment leaves the
existing PageGuide browser environment untouched. The tested browser is bundled
Chromium 148.0.7778.96. The script enables native experimental WebMCP features.
It does not polyfill missing browser APIs.

## Probe native site support

```sh
"$HOME/.local/share/pageguide-webmcp-venv/bin/python" examples/webmcp/scratch_demo.py \
  -o pageguide-output/scratch-native-probe
```

The probe reads tools **before any adapter registration**, captures the Create
link with an arrow, and reports browser/API availability and discovered tools.
On the live Scratch homepage tested on 2026-10-22, Chromium exposed WebMCP but
Scratch provided **zero tools**. That run alone does not complete the navigation
task: `task_completed` remains false. Results describe this page and browser at
capture time; other pages/versions can differ.

## Explicit local adapter demonstration

```sh
"$HOME/.local/share/pageguide-webmcp-venv/bin/python" examples/webmcp/scratch_demo.py \
  --demo-adapter -o pageguide-output/scratch-webmcp-demo
```

`--demo-adapter` registers a **temporary local test tool** named
`pageguide_demo_open_scratch_editor` in the isolated page. This tool discovers the
existing visible Create link and rejects ambiguous links or unexpected origins
and destinations. Its description and saved evidence explicitly identify it as a
local adapter, **not native Scratch functionality**. It disappears with the
browser session and does not modify Scratch's server or source.

The script discovers and calls this tool through WebMCP, then independently
checks both the resulting editor URL and visible Code tab. Tool success alone is
not treated as proof of navigation. The final screenshot points to that Code tab.
No login or project publishing is performed. The browser closes on completion or
failure. Output directories must be new; old runs are never overwritten.

Use `--headed` to watch in a desktop environment. Headless is the default.

## Simple coding task: move the cat

```sh
"$HOME/.local/share/pageguide-webmcp-venv/bin/python" examples/webmcp/scratch_demo.py \
  --demo-adapter --code-demo -o pageguide-output/scratch-cat-move
```

This adds **when green flag clicked → move 50 steps**, executes Scratch's green
flag operation, and verifies both the actual sprite position and rendered x
field change from `(0, 0)` to `(50, 0)`. It captures orange code evidence and green
result evidence, then saves a locally downloadable `cat-move-50.sb3`. Load that
file through Scratch's **File → Load from your computer** to keep editing.

The coding tools are explicitly local WebMCP adapters. They use the current
editor's Scratch VM, located through its React tree, to add the real connected
blocks, run the real project and export its assets. This integration can break
when Scratch changes its internals; it is a test, not a public Scratch API. The
adapter requires an empty sprite workspace and never replaces an existing
program. Execution uses native WebMCP; Playwright verifies the visible blocks,
position field and resulting screenshots. The exported SB3 is checked for the
connected commands and numeric input. No project is uploaded or published.

Screenshot callouts now support colors and arrow/outline styles rather than a
fixed purple label; see the main README for all `callout_style` options.

## Inspect evidence

JSON stdout and `result.json` include:

- Native API/tool discovery before adapter injection and the execution API used.
- Whether navigation completed, and whether a local adapter was enabled.
- Probe and final-state citation URLs, PNG paths and local test reports.

Ctrl-click a returned citation in Herdr with `pageguide.evidence` enabled to open
its **Web Evidence** pane. The citations embed original/arrow screenshots plus
captured text and an explicitly labelled local browser-test report. They work
after the browser closes; PNG artifacts are not required by the pane. Press
**D** for details, **O** to compare original/annotated images, **0** to fit, and
**Q** to close. Citation URLs refer to snapshots on the machine that generated
them; collaborators must run the demo locally.

`trajectory.json` retains the page captures. `result.json` records the probe,
WebMCP call result, final assertion outcome, and evidence links. The flow is
explicit test code; it is not an autonomous website planner.

## API versions

The adapter uses `document.modelContext` when available and the earlier
`navigator.modelContext` otherwise. Current API discovery/execution uses
`getTools()` / `executeTool()`. Chromium 148 instead exposes discovery/execution
through its native `modelContextTesting.listTools()` / `executeTool()` testing
interface; the test records which interface it used. An unsupported browser is
reported as unavailable, never silently replaced with ordinary Playwright clicks.

See the [Chrome WebMCP guide](https://developer.chrome.com/docs/ai/webmcp) and
[Imperative API reference](https://developer.chrome.com/docs/ai/webmcp/imperative-api).
WebMCP is experimental, so future browser revisions may require updates.

## Offline regression checks

```sh
"$HOME/.local/share/pageguide-webmcp-venv/bin/python" tests/webmcp_check.py -v
```

These run against intercepted HTTPS route fixtures, not Scratch's live servers.
They exercise real native WebMCP registration/execution, explicit opt-in, absent
browser support, destination validation and evidence persistence after browser
close/artifact removal. They require the newer browser and are kept separate
from the standard browser checks pinned to Playwright 1.51.

# Live on-screen arrows (big-arrow app guides)

PageGuide can teach a macOS app task by putting a single on-screen arrow on one
control at a time, in the order you'd do them, and letting you decide whether to
click it. There is no checkpoint, pause, or `done`/`allow` step — the arrow
points, you choose. Every step is saved as evidence (the real arrow overlay,
captured live and cropped), and in a Herdr terminal you Ctrl+click each citation
to see the screenshot.

This doc covers three things: **how to use the feature**, **what apps are
supported**, and **how to prompt for it**.

---

## 1. How to use the feature

The guide runs in **point-and-decide** mode: the arrow highlights one control,
you decide whether to click it, and the next arrow appears after you act. The
`safety.level` of a step (`read_only`, `reversible`, `user_required`,
`irreversible`, `unspecified`) is **advisory only** — a risky step says so in the
arrow text, but nothing is blocked. You are always the one who clicks.

There are two execution paths:

| Path | Who clicks | How it's presented |
| --- | --- | --- |
| **Manual** (default for "how do I…") | You | Live arrows via `run_live_arrow_guide(steps)`; each uses `bigarrow point --until-click --follow --no-animation`. Clicking a target advances to the next arrow; closing it or losing the target stops the sequence. Shown with `trajectory.evidence('guide', 'manual')`. |
| **Automatic** | The agent | Each action wrapped in `trajectory.perform(...)`; the terminal keeps a highlighted before-frame and an independent after-frame per step. Shown with `trajectory.evidence('guide', 'auto')`. |

Every completed step is saved as an ordered pair: the control highlighted just
before activation (`action_screenshot_evidence`), then the independently captured
result (`after_screenshot_evidence`). A target you haven't clicked yet has no
after-state.

### Capturing the real arrow as evidence

To make a step's saved evidence match the on-screen arrow exactly, the adapter
shows the real overlay (`bigarrow point --style box --color orange`), captures the
screen while it's up, and records the step with
`ActionTrajectory.observe_overlay(step_id, label, action, observation,
target_region, overlay_region, target=...)`. `overlay_region` is the union of
bigarrow's `sign` and `target` rects (from its `--json` output), scaled to
pixels. This stores **only the overlay crop**, so the evidence uses the exact
wording and colour you saw, and the citation loads fast (~0.5–0.8 MB vs ~5 MB for
a full-display capture). Prefer this over `highlight_region`'s synthetic outline.

### Requirements

- **bigarrow 0.5.1 or newer** on the MCP host's `PATH` (`bigarrow doctor` reports
  version and display geometry). Older versions lack the global screen bounds
  used by `--follow` / `--until-click`.
- **Accessibility** permission for the terminal / MCP host (System Settings →
  Privacy & Security → Accessibility) so the arrow can find controls by role/name.
- **Screen Recording** permission for screenshot evidence. App automation may also
  request macOS Automation permissions.
- Run the feature on the Mac where the target app is visible — not on a remote or
  Linux agent. The server and capture adapter must run where the overlay is drawn.

### Viewing the evidence

- **Herdr terminal** (`HERDR_ENV=1` with the `pageguide.evidence` plugin):
  Ctrl+click a citation to open it in-terminal; press `q` or `Esc` to close.
- **Other terminals** (tmux, WezTerm, plain): copy the link and run `pg open`
  (`pg open --popup` inside tmux). Never open evidence links in a browser.
- If bigarrow is missing, stale, or lacks global screen bounds, the saved terminal
  evidence is kept and the overlay is reported as unavailable — an unverified
  screenshot crop is never turned into a live target.

---

## 2. What apps are supported

The live-arrow feature is currently **supported** with these four macOS apps (Numbers,
Weather and Stickies are also tested on a clean install; Chrome needs the one-time setting
below). The packaged `pageguide-apps` MCP server rejects other application
names. Accessibility support in `bigarrow` does not by itself mean PageGuide has
tested or supports another app.

| Supported and tested app | Tested use |
| --- | --- |
| **Apple Numbers** | Guide verified accessible controls in a visible workbook, including the managed toy sales workbook and cell-formatting flows. |
| **Weather** | Guide the Search field and visible search-result controls. |
| **Stickies** | Guide verified controls for a local test note. |
| **Google Chrome** | Guide a real website in your own browser: pick the tab by its title, then point at named page controls (links, buttons, fields). Arrows only point; you do every click and type. |

### Google Chrome: one-time setting

Chrome hides the controls inside a web page from other apps until you turn on its
accessibility mode. Without it, only Chrome's own toolbar and tabs can be found by name.

1. In Chrome, open `chrome://accessibility`.
2. Turn on **Native accessibility API**. It takes effect straight away, no restart.
   (Alternatively start Chrome with `--force-renderer-accessibility`.)

Then ask, for example: "show me step by step how to open the Google coding assessment on
the Hack2Hire tab". The guide puts the right tab in front by its title, finds each control by
its visible name, and moves to the next arrow when you click. If a control can't be found by
name (a canvas, a map, or an image), the guide says so instead of guessing where it is. It
never clicks, types, signs in, or enters credentials for you.

Do not advertise Calendar, Voice Memos, CapCut, QuickTime Player, Progress Tracker,
System Settings, other browsers, or arbitrary native apps as supported by this live-arrow MCP server.

---

## 3. How to prompt for it

Describe the task in plain language and name the app. Phrasing decides the mode:

- **Guide mode** — you want to learn and click yourself. Phrase it as a question:
  "how do I…", "show me step by step…", "teach me…", or "which button do I click
  to…".
  - "How do I change the colour of a filled cell from blue to red in Numbers?"
  - "Show me step by step how to search for Ho Chi Minh City in Weather."
  - "Teach me how to work with this local note in Stickies."
- **Completion mode** — you want the result done for you. Phrase it as an
  instruction: "create…", "change…", "do this for me".
  - "Change the selected Numbers cell to red."
  - "Search for San Francisco in Weather."

Tips for a good guide:

- Name the app (and the document/window if several are open) so the right file is
  raised before its control is highlighted.
- If a step changes or deletes data, the arrow text will say so — you decide
  whether to click.
- After the walkthrough you get a recap with one Ctrl+clickable screenshot per
  step (see **Viewing the evidence** above).

---

## For agents

Read `skills/pageguide/references/mcp-apps.md` first, then classify the request as
completion or guide mode. In guide mode, record each target the arrow points at
with `trajectory.observe(...)` (manual) or wrap each adapter action in
`trajectory.perform(...)` (auto), and use `ActionTrajectory.observe_overlay(...)`
to persist the real arrow as evidence. The saved PageGuide evidence is the source
of truth; a live `bigarrow` overlay is an optional second renderer, never a second
verification system.

For the packaged `pageguide-apps` MCP server, follow one structured sequence:

1. Confirm the requested app is Numbers, Weather, Stickies, or Google Chrome. Do not claim live-arrow
   support for another app.
2. Check status and open the requested supported app if needed.
3. Probe every currently visible named control required by the task.
4. Copy each probe's returned `target` object unchanged into an `ArrowStep` with
   an `action` string.
5. Call `live_arrow_guide` once with the complete ordered step list. Do not call
   it separately for controls that are already verified.
6. If typing or an earlier click must create controls that are not visible yet,
   end that phase, observe the changed UI, and submit one new ordered list for the
   newly visible controls.

After the final target click, PageGuide automatically displays a green **Done**
notification over the app with an **X** button. The user dismisses it; agents must
not add a fake completion target to the step list. Interrupted guides do not display
the Done notification.

The MCP schema distinguishes `kind: "accessibility"` targets (an exact verified
`name` and optional `role`) from `kind: "screen_bounds"` targets (exactly four
verified global desktop coordinates). Never inspect the server source to infer
the schema, convert screenshot fractions to desktop coordinates, or describe an
unresolved target as if an arrow appeared.

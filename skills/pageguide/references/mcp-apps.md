# MCP application task evidence

For setup, supported app demos, MCP/Python examples, real-overlay capture, and an
implementation file map, see [Live arrow evidence](../../../docs/live-arrow-evidence.md).

Use this workflow whenever a coding agent connects to an application through MCP
to perform or explain a task. Evidence is captured during the interaction, not
reconstructed from one final screenshot.

## Choose the answer mode

- **Completion mode** — requests such as “create”, “change”, “filter”, or “do this”.
  The answer leads with the final verified `after_screenshot_evidence`. Intermediate
  action captures remain in the manifest but do not overwhelm the completion report.
- **Guide mode** — requests such as “how do I”, “show me step by step”, “teach me”,
  or any follow-up asking which button was clicked. The workflow is simple: **the big
  arrow points at one specific control at a time, in reading/execution order, and the
  user decides whether to click it.** There is no checkpoint, no pause, and no
  `done`/`allow` protocol. It has two execution paths:
  - **Manual (default)** — the user clicks. Record each target the arrow points at with
    `trajectory.observe(...)` (or `perform` when the agent performs a step on the user's
    behalf), then run the on-screen arrows with `run_live_arrow_guide(steps)`. Each arrow
    points at its target and dismisses when that target is clicked or is closed by the
    user; the user is free to click it or not. Present it with
    `trajectory.evidence('guide', 'manual')` (`delivery: 'live-arrows'`,
    `execution: 'point-and-decide'`).
  - **Automatic** — the agent clicks. Wrap every adapter action in `perform`. The agent
    acts, while the terminal keeps the highlighted before-frame and the independently
    captured after-frame for every step. Use `trajectory.evidence('guide', 'auto')`.

Both paths present every completed interaction as an ordered pair:
1. `action_screenshot_evidence`: the exact control highlighted immediately before activation.
2. `after_screenshot_evidence`: the independently captured result immediately afterward.

Use `trajectory.evidence('completion')`, `trajectory.evidence('guide', 'manual')`,
or `trajectory.evidence('guide', 'auto')`. Do not manually substitute an after-state
citation for an action citation.

## Capturing the real arrow as evidence

To make a step's saved evidence match the on-screen arrow exactly, show the real
bigarrow overlay (`bigarrow point --style box`), capture the screen while it is up,
and record the step with `ActionTrajectory.observe_overlay(step_id, label, action,
observation, target_region, overlay_region, target=...)`. `target_region` and
`overlay_region` are the control's and the whole overlay's pixel bounds in the
capture (the overlay's bounds are the union of bigarrow's `sign` and `target` rects
from its `--json` output). This stores **only the overlay crop**, so:

- the evidence uses the exact wording and colour the user saw (no synthetic redraw), and
- the citation payload stays small and loads fast (a full-display capture is multiple
  MB; the crop is a fraction of that).

Prefer this over `highlight_region`, which draws a separate synthetic outline and must
be computed against a shadow-free capture to stay aligned.

## Safety level is advisory, not a gate

Every step still carries `safety.level`: `read_only`, `reversible`, `user_required`,
`irreversible`, or `unspecified`. This is recorded in the evidence and worth naming in
the arrow's sign text (for example, "this changes the document") so the user can judge
before clicking. It no longer gates, pauses, or blocks the guide: the user, not the
agent, decides whether to perform a `user_required` or `irreversible` step by clicking
the control the arrow points at. For a destructive step the agent should still say so
plainly in the arrow text and the explanation; it simply does not stop and wait.

## Terminal first, live arrow second

The saved PageGuide evidence is the source of truth. A live arrow is an optional
second renderer, not a second verification system. A semantic target may include
`screen_bounds: [x, y, width, height]` in global top-left logical points. Build or
show the overlay with:

```python
command = bigarrow_command(step, purpose='action')
show_bigarrow(step, purpose='confirmation')
```

Action arrows are orange; confirmation arrows are green. Screenshot fractions are
not accepted as desktop coordinates. If `bigarrow` is absent, stale, or lacks global
screen bounds, retain terminal evidence and report the overlay as unavailable. Never
convert an unverified screenshot crop into a live-screen target.

For a live click-to-advance walkthrough, call `run_live_arrow_guide(steps)` or the
MCP `live_arrow_guide` tool. It prefers `--element/--app/--role` targets, adds
`--follow`, and runs foreground `bigarrow point --until-click --no-animation --json`.
When several files or windows are open, set `window` (or `document`) on each target,
or pass `window` to the MCP tool. PageGuide then uses `--app "Application:Window"`
so the exact file is raised before its control is highlighted.
`bigarrow` watches the target click; the same worker immediately starts the next
prebuilt command without a terminal round trip. A click on the sign/shaft, timeout,
target loss, or app error interrupts the sequence instead of advancing. Require
bigarrow 0.5.1 or newer and Accessibility permission for the terminal or MCP host.
After every target in the sequence is clicked, the worker shows a green **Done**
notification over the target app with an **X** close button. It remains until the user
dismisses it (or its duration expires). Interrupted guides never show Done.

## Capture contract for every action

1. Discover the target semantically (native API, Accessibility, visible text/OCR,
   then checked coordinates only as a fallback).
2. Capture the app window at native pixel resolution before acting.
3. Draw a tight outline around the exact control.
4. Save a separate contextual crop around that outline. The crop must retain at
   least 640×360 pixels when the source permits, include nearby labels/toolbars,
   and never be produced by enlarging a tiny target-only crop.
5. Activate the control.
6. Capture the resulting app state immediately, then run verification.
7. Store target identity, before/after state, difference, verification, timestamp,
   parent step, and hash link in the trajectory manifest.

Preserve the original full-resolution screenshot. **C** shows the contextual crop,
**V** returns to the full annotated image, and **O** compares original and annotated
pixels.

## Action controls that disappear

Menus and popovers must be captured while open, before selecting their item. Split
navigation into separate actions when necessary (for example, open **Organize**,
highlight **Create Pivot Table**, then highlight **On New Sheet**). Prefer an
equivalent in-window toolbar control when it performs the same action and can be
captured without exposing other applications. Never use an unrelated final image as
the action screenshot, and never capture the entire desktop merely to include a
system menu when that could reveal private content.

If a control cannot be captured safely, retain the semantic target and mark visual
action evidence unavailable instead of inventing or reusing evidence.

## Adapter requirements

- In auto mode wrap each adapter method in `ActionTrajectory.perform`; in manual mode
  record each target the arrow points at with `ActionTrajectory.observe`.
- Do not call `capture_steps(..., screenshot=final_image)` for a teaching guide;
  that legacy pattern repeats the final state and is not an action trajectory.
- Emit progress only after the step has been appended to the hash chain.
- Retain failed and skipped steps so a viewer can show what actually happened.
- Completion evidence must come from the last verified state, not merely the last
  attempted action.
- Every step records `actor`, `target`, optional `result_target`, before/after
  evidence, and verification, appended to the hash chain in order.

Before returning a guide, check that every actionable step has a semantic target, an
action citation, and a contextual crop; steps the agent performed (auto, or a manual
step done on the user's behalf) also carry an after-state citation and a verification
record, while a target the user has not yet clicked has no after-state. Before returning
a completion answer, check that the selected final step is verified and its after-state
directly proves the requested result.

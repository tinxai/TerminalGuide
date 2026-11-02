# MCP application task evidence

Use this workflow whenever a coding agent connects to an application through MCP
to perform or explain a task. Evidence is captured during the interaction, not
reconstructed from one final screenshot.

## Choose the answer mode

- **Completion mode** — requests such as “create”, “change”, “filter”, or “do this”.
  The answer leads with the final verified `after_screenshot_evidence`. Intermediate
  action captures remain in the manifest but do not overwhelm the completion report.
- **Guide mode** — requests such as “how do I”, “show me step by step”, “teach me”,
  or any follow-up asking which button was clicked. It has two execution paths:
  - **Manual checkpointed bundle (default)** — safely pre-capture every currently
    available instructional step, then call `trajectory.bundle()` to return one
    collection the human can browse with **N/P**. Bundle preparation may execute only
    actions declared `read_only`, or `reversible` actions with a rollback function and
    successful rollback verification. End the collection with one `request_user_action`
    checkpoint before the first mutation, sensitive operation, user choice, or action
    without verified restoration. The user replies `done` after performing it, then
    `record_user_result` verifies the state; or replies `allow`, then
    `perform_allowed_action` executes only that exact pending checkpoint. Generate the
    next safe bundle afterward. There is no separate manual-live path.
  - **Automatic** — wrap every adapter action in `perform`. The agent acts, while the
    terminal still keeps the highlighted before-frame and independently captured
    after-frame for every step. Set `requires_user_confirmation=True` for approval,
    permissions, payments, CAPTCHA, 2FA, signatures, or another human-only boundary;
    `perform` records an `awaiting_confirmation` step and does not call the action until
    it is retried with `user_confirmed=True`. Use `trajectory.evidence('guide', 'auto')`.

Both paths present every completed interaction as an ordered pair:
1. `action_screenshot_evidence`: the exact control highlighted immediately before activation.
2. `after_screenshot_evidence`: the independently captured result immediately afterward.

Use `trajectory.evidence('completion')`, `trajectory.evidence('guide', 'manual')`,
or `trajectory.evidence('guide', 'auto')`; use `trajectory.bundle()` for the manual
collection. Do not manually substitute an after-state citation for an action citation.

## Manual bundle safety boundary

Every step carries `safety.level`: `read_only`, `reversible`, `user_required`,
`irreversible`, or `unspecified`. Only the first two can enter a pre-executed bundle.
A reversible step must provide `rollback` and may provide `verify_rollback`; failure
makes the step fail and stops bundle generation. Prefer a duplicate or sandbox file
instead of touching the original. Never rely on an assumed Undo command. `user_required`,
`irreversible`, and `unspecified` actions become checkpoints and are not executed while
building the bundle.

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

- Wrap each adapter method in `ActionTrajectory.perform`.
- Do not call `capture_steps(..., screenshot=final_image)` for a teaching guide;
  that legacy pattern repeats the final state and is not an action trajectory.
- Emit progress only after the step has been appended to the hash chain.
- Retain failed and skipped steps so a viewer can show what actually happened.
- Completion evidence must come from the last verified state, not merely the last
  attempted action.
- Every step records `actor`, `requires_user_confirmation`, `target`, optional
  `result_target`, before/after evidence, and verification. A pending human request
  is retained in the hash chain; its result is appended as a child rather than
  mutating history.

Before returning a guide, check that every actionable step has a semantic target,
an action citation, a contextual crop, an after-state citation, and a verification
record. Before returning a completion answer, check that the selected final step is
verified and its after-state directly proves the requested result.

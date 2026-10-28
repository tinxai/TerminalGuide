# MCP application task evidence

Use this workflow whenever a coding agent connects to an application through MCP
to perform or explain a task. Evidence is captured during the interaction, not
reconstructed from one final screenshot.

## Choose the answer mode

- **Completion mode** — requests such as “create”, “change”, “filter”, or “do this”.
  The answer leads with the final verified `after_screenshot_evidence`. Intermediate
  action captures remain in the manifest but do not overwhelm the completion report.
- **Guide mode** — requests such as “how do I”, “show me step by step”, “teach me”,
  or any follow-up asking which button was clicked. Present every logical interaction
  as an ordered pair:
  1. `action_screenshot_evidence`: the exact control highlighted immediately before activation.
  2. `after_screenshot_evidence`: the independently captured result immediately afterward.

Use `trajectory.evidence('completion')` or `trajectory.evidence('guide')`; do not
manually substitute an after-state citation for an action citation.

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

Before returning a guide, check that every actionable step has a semantic target,
an action citation, a contextual crop, an after-state citation, and a verification
record. Before returning a completion answer, check that the selected final step is
verified and its after-state directly proves the requested result.

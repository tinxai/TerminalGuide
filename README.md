# Visual PR reviews with PageGuide

## How to start?

Two ways to start the same approval-first workflow:

- **Agent chat:** `$pg prepare a PR for these changes`.
- **Terminal:** `pg pr`.

Both **assess the logical changes first**, then produce a **local PR draft, HTML preview, and curated PageGuide evidence**. After the user reviews and approves it, `pg pr publish REPORT --approve` uploads the reviewed artifacts and creates or updates the GitHub PR.

**Why it helps:** reviewers can see the relevant code, understand newly added components, and inspect visible UI changes—instead of reconstructing everything from a raw diff.

**Quick example:** imagine a PR adds SQLite storage and changes an app’s **Export** button to **Export report**. PageGuide shows the highlighted save-function edit, a before/after diagram with the new database marked **+ ADDED**, and app screenshots with an arrow pointing at the renamed button. Reviewers can see **what changed, where it fits, and what it looks like** in one PR.

![Quick example: highlighted code edit, added SQLite database, and app UI before/after](https://github.com/tinxai/pageguide_terminal/blob/de9f11049d7e0ca85eab09be731d9eff46ace22e/quick-example-overview.png?raw=true)

*Local demo evidence: source-backed code and diagrams, plus actual Chromium captures. Click the image to enlarge.*

## Quick setup

### After this feature is merged into main

Install/update the skill:

```sh
npx skills add tinxai/pageguide_terminal -g
```

Then ask your agent:

```text
$pg prepare a local PR for my changes. Explain what changed and why,
include relevant code, before/after diagrams and UI evidence,
and show me the preview before publishing anything.
```

**Prefer the terminal?** Once the `pg` launcher is installed:

```sh
pg pr                                      # assess, select a few previews, review locally
pg pr publish REPORT_DIRECTORY --approve   # only after you approve
```

If the launcher is missing, install it once from the installed skill:

```sh
python3 ~/.agents/skills/pg/scripts/pageguide.py setup --pr --launcher
export PATH="$HOME/.local/bin:$PATH"
```

The path above is the global Codex skill location; replace it with your installed skill path if different (for example, `~/.claude/skills/pg`). This prepares PR rendering dependencies in PageGuide's isolated environment and installs the `pg` command—no per-project virtualenv or attachment JSON is required for a basic code review.

For GitHub publication, authenticate once:

```sh
gh auth login
```

Your account also needs repository write access.

<details>
<summary>Try this before merge / advanced configuration</summary>

From a checkout of this feature branch, `python3 install.py` installs the skill and launcher. Restart/reload your agent if necessary and ensure `~/.local/bin` is on PATH.

[Installed agent PR workflow](https://github.com/tinxai/pageguide_terminal/blob/4540063fa7f64666fbbaa94a611563b3ba55b2ba/skills/pageguide/references/pr.md) · [Capture schemas and advanced options](https://github.com/tinxai/pageguide_terminal/blob/4540063fa7f64666fbbaa94a611563b3ba55b2ba/docs/pr-evidence.md)

</details>

## How important changes are selected

The default is now **ATAM-informed PR triage**, not a screenshot of every diff page.

1. Group related implementation, callers, schema and tests by architectural/behavioral **outcome**.
2. Identify quality attributes and scenarios; explain technical risk using **checked source quotes**. This is an authored judgment, not a proven risk score.
3. Use **business importance only from explicit stakeholder priorities**; otherwise show **unknown**. Diff size is not importance.
4. Select at most **three focused code previews total**. Keep relevant supplied diagrams/UI captures and every file's full textual diff. Do not invent unavailable visual evidence.
5. Review locally, then publish **only after approval**.

This is a lightweight adaptation of [SEI's Architecture Tradeoff Analysis Method (ATAM)](https://www.sei.cmu.edu/library/atam-method-for-architecture-evaluation/), **not a full ATAM evaluation or an official screenshot-ranking algorithm**.

Unchanged assessments and code images are cached. In the real repository check, **21 changed files became five assessed outcomes and three code images**, with 18 files retained as text-only diffs. An unchanged rerun took **3.3 seconds**, without a model call. The first uncached model assessment can still take about a minute.

```sh
pg pr --max-code-previews 0  # text review; retain supplied diagrams/UI
pg pr --refresh              # reassess and regenerate cached previews
```

Documentation/configuration are not routinely rendered into images. The old exhaustive export is available only with explicit `--full-code-evidence`.

## Scope and safety

- Code evidence covers committed merge-base-to-head changes. Commit the changes you want reviewed first.
- The chat agent can author diagrams and prepare authorized UI captures. Terminal drafting does not invent missing screenshots or run project/app actions automatically.
- Diagram source comes from the selected base/head commits; the user's checkout is not switched.
- Agent-assisted prose may use the installed agent's model provider. `pg pr --no-agent` skips model calls.
- Nothing is pushed/uploaded by draft generation. Publication requires explicit `--approve`, rejects stale drafts, and preserves manual PR prose outside its managed section by default.
- PDF evidence remains supported, but the examples below focus on code, database additions, and app UI changes.

## Current implementation and validation

**Source:** `4540063fa7f6` · **21 changed files** · **56 PR-related tests and 11 setup/routing tests passed locally**.

[Complete source changes](https://github.com/tinxai/pageguide_terminal/pull/85/files) · [Triage method and schemas](https://github.com/tinxai/pageguide_terminal/blob/4540063fa7f64666fbbaa94a611563b3ba55b2ba/skills/pageguide/references/pr-triage.md)

### Assessment from this feature branch

Business importance is unknown because no stakeholder priority ratings were supplied. Technical risk below is the agent’s source-backed assessment, not independent runtime verification.

| Logical outcome | Business importance | Technical risk | Selected code image |
| --- | --- | --- | --- |
| Publish reviewed artifacts through a separate approval gate | unknown | high | pr_publish.py |
| Generate commit-pinned local review reports | unknown | medium | pr_evidence.py |
| Assess outcomes before selecting bounded evidence | unknown | medium | pr_triage.py |
| Attach explicit before/after evidence without claiming runtime proof | unknown | medium | Text/source evidence retained |
| Reduce repeated citation provenance inspection | unknown | low | Text/source evidence retained |

All five outcomes remain explained even though only three receive a code preview. The assessment records source anchors, scenarios, priority basis, missing visuals and selection reasons.

<details>
<summary>Current feature evidence — three focused code previews, not an exhaustive gallery</summary>

#### skills/pageguide/scripts/pr_evidence.py

Routes the CLI and installed skill into a local report workflow covering merge-base-to-head changes. Reports preserve every file's diff, provide planning output before assessment, and expose progress and cancellation state.

![Selected code evidence](change-011-1.png)

#### skills/pageguide/scripts/pr_publish.py

Adds GitHub publication that checks approval, report state, HEAD, and tracked source cleanliness. It pushes without force, stores selected generated assets on a separate evidence branch, preserves unmanaged PR prose, and records upload recovery information.

![Selected code evidence](change-012-1.png)

#### skills/pageguide/scripts/pr_triage.py

Adds authored or agent-generated scenario/risk assessments with checked source anchors and stakeholder-only importance inputs. Selection normally allocates one excerpt per outcome within a three-image budget; deterministic fallback remains explicitly unassessed. Validated assessm

![Selected code evidence](change-014-1.png)

</details>

<details>
<summary>Complete file inventory — textual diffs for all 21 files</summary>

| File | Evidence | Source |
| --- | --- | --- |
| docs/pr-evidence.md | text-diff-only; no screenshot selected | [Full diff](change-001.diff) |
| install.py | text-diff-only; no screenshot selected | [Full diff](change-002.diff) |
| skills/pageguide/SKILL.md | text-diff-only; no screenshot selected | [Full diff](change-003.diff) |
| skills/pageguide/references/pr-triage.md | text-diff-only; no screenshot selected | [Full diff](change-004.diff) |
| skills/pageguide/references/pr.md | text-diff-only; no screenshot selected | [Full diff](change-005.diff) |
| skills/pageguide/scripts/evidence_index.py | text-diff-only; no screenshot selected | [Full diff](change-006.diff) |
| skills/pageguide/scripts/git_diff.py | text-diff-only; no screenshot selected | [Full diff](change-007.diff) |
| skills/pageguide/scripts/pageguide.py | text-diff-only; no screenshot selected | [Full diff](change-008.diff) |
| skills/pageguide/scripts/pr_callout.py | text-diff-only; no screenshot selected | [Full diff](change-009.diff) |
| skills/pageguide/scripts/pr_compare.py | text-diff-only; no screenshot selected | [Full diff](change-010.diff) |
| skills/pageguide/scripts/pr_evidence.py | focused-excerpt | [Full diff](change-011.diff) |
| skills/pageguide/scripts/pr_publish.py | focused-excerpt | [Full diff](change-012.diff) |
| skills/pageguide/scripts/pr_render.py | text-diff-only; no screenshot selected | [Full diff](change-013.diff) |
| skills/pageguide/scripts/pr_triage.py | focused-excerpt | [Full diff](change-014.diff) |
| skills/pageguide/scripts/pr_visuals.py | text-diff-only; no screenshot selected | [Full diff](change-015.diff) |
| skills/pageguide/scripts/setup_env.py | text-diff-only; no screenshot selected | [Full diff](change-016.diff) |
| tests/test_evidence_index.py | text-diff-only; no screenshot selected | [Full diff](change-017.diff) |
| tests/test_pr_evidence.py | text-diff-only; no screenshot selected | [Full diff](change-018.diff) |
| tests/test_pr_publish.py | text-diff-only; no screenshot selected | [Full diff](change-019.diff) |
| tests/test_pr_triage.py | text-diff-only; no screenshot selected | [Full diff](change-020.diff) |
| tests/test_setup_env.py | text-diff-only; no screenshot selected | [Full diff](change-021.diff) |

</details>

Validation covers source/requirement checking, unknown priority preservation, image budgets, cache reuse/invalidation, diagrams, UI comparisons, and refusing publication before explicit approval or while planning is incomplete. Actual app/diagram fixtures below remain clearly separate from the feature’s source changes.

The first model response during the live check had an invalid source anchor and was rejected; a later valid assessment was source-checked and cached. Native macOS/bigarrow capture was not tested on this Linux host.

Reproduce the targeted tests:

```sh
python3 -m unittest discover -s tests -p "test_pr_*.py"
python3 -m unittest discover -s tests -p test_setup_env.py
```

---
# Three demonstrated examples

These are **explicit local demonstration fixtures**, separate from this feature repository. The diagrams use actual committed before/after fixture source, and the UI images are real Chromium captures—not generated pictures of an app.

## 1. Code change — explain a general edit

**Example:** a report-saving function changes from returning an in-memory dictionary to calling a persistence function.

| Before | After |
| --- | --- |
| `return dict(report)` | `return persist_report(report)` |

The workspace shows the file tree, old/new source numbers, highlighted lines, and an explanation connected to the change.

![General code-change example with highlighted source and explanation card](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-code.png?raw=true)

## 2. Adding a database — show exactly what is added

**Before:** `Submit report → Report service`. **There is no database component or persistence relationship.**

**After:** the new **SQLite reports** database appears with a green **+ ADDED** outline, and a new **persists report** relationship connects the service to it. The modified service is highlighted separately.

![Before diagram without a database; after diagram with the newly added SQLite database and relationship](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-database-comparison.png?raw=true)

[Full BEFORE diagram](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-database-before.png) · [Full AFTER diagram](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-database-after.png)

This is a genuine source change in the demo fixture, **not a database being added to PageGuide itself**. A separate fixture check [persisted one report in SQLite](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/fixture-backend-test.log).

## 3. App UI change — point at the visible difference

**Example:** a blue **Export** button becomes a green **Export report** button with updated styling.

The same UI state was loaded from each committed HTML version in Chromium. The button's visibility and exact text were asserted before each screenshot. Large labelled orange arrows identify the specific control that changed.

![Actual browser-captured app UI before and after: Export becomes Export report](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-ui-comparison.png?raw=true)

<details>
<summary>View the full app captures with arrows</summary>

### BEFORE — blue Export button

![Full app BEFORE capture with arrow](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-ui-before.png?raw=true)

### AFTER — green Export report button

![Full app AFTER capture with arrow](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-ui-after.png?raw=true)

[Untouched before capture](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-ui-before-original.png) · [Untouched after capture](https://github.com/tinxai/pageguide_terminal/blob/5fed877b3e7cd4c2a17bd2d2164cd891619836c8/example-ui-after-original.png)

</details>

**What this proves:** the control's text, colour, and shape visibly changed in the local fixture. **Not tested:** clicking Export, a production app, or a native bigarrow overlay. These arrows are synthetic PageGuide annotations; real-overlay screenshots are supported separately without redrawing them.

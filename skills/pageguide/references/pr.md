# PR mode: draft locally, publish only after approval

Use this workflow whenever `$pg` / `/pageguide` is active and the user asks to
create, prepare, open, or update a pull request for their changes. Do not merely
explain the feature or return unrelated citations. Route to the packaged `pg pr`
workflow. This is a skill workflow, not a new agent API channel or a Git hook.

There are two entry points and the same two outcomes:

- **Agent chat:** `$pg create a PR for these changes`.
- **Terminal:** `pg pr` (or `python3 SKILL_DIR/scripts/pageguide.py pr`).
- **Outcome 1:** local HTML review, draft.md, source-linked evidence, and images.
- **Outcome 2:** after explicit approval, uploaded evidence and a GitHub PR.

## Agent workflow

1. Inspect Git status, branch and requested base. Do not silently discard changes,
   switch branches, commit, or push. Explain that evidence covers committed
   merge-base-to-head changes; ask before committing uncommitted work.
2. **Assess first, before screenshots.** Read [pr-triage.md](pr-triage.md) and use
   ATAM-informed PR triage: group related edits by behavioral/architectural outcome,
   identify quality attributes and scenarios, and explain technical risk with exact
   source anchors. Business importance must come from explicit stakeholder input;
   otherwise mark it unknown. This is not a full ATAM evaluation. Write a pinned
   triage JSON and a Markdown description: **What changed**, **Why this helps**,
   **Setup and use**, **Not verified**. Never use line count as importance.
3. Choose a small evidence set for those assessed outcomes:
   - **Code:** at most three focused excerpts in total by default, usually one per
     logical outcome. All other files retain full textual diffs. No routine docs,
     configuration, or exhaustive line-by-line screenshots. Cached unchanged
     excerpts are reused. Keep all significant risks in the assessment even when
     the image budget is exhausted.
   - **Adding/changing database or architecture:** read `diagram.md` and
     `workspaces.md`. Author separate **base** and **head** workspaces with exact
     quotes from the corresponding commits. Keep stable component IDs across
     versions. Added nodes/edges and removed nodes/edges are reported explicitly.
     Use database nodes only for real stores. An authored graph is not a runtime trace.
   - **App/website UI:** read `web.md` or `mcp-apps.md`, as appropriate. With
     permission, run the actual old and new versions in isolated worktrees or test
     fixtures and capture the same control/state. Do not change the user's checkout
     or execute arbitrary project scripts without authorization. Attach both actual
     captures, their pixel target bounds, and descriptive ui_label values. If only
     the new capture is available, say the baseline is missing; never fabricate it.
   - **PDF:** read `pdfs.md`. Select actual base/head pages and exact quotes.
4. Generate the local draft using the installed skill, not a repository-relative
   script assumed to exist in the user's project:

   ```sh
   python3 SKILL_DIR/scripts/pageguide.py pr --repo /path/to/project \
     --base origin/main --head HEAD --no-agent \
     --description /path/to/description.md --triage /path/to/triage.json \
     --attachments /path/to/captures.json \
     --output /path/to/project/pageguide-output/pr-review
   ```

   Omit attachments when no extra captures/notes are available. Supply
   `--requirements /path/to/requirements.json` only for actual stakeholder ratings
   referenced by the triage. `--no-agent` avoids recursive drafting. Review
   triage.json and the complete file inventory, not just selected images. A missing
   requested diagram/UI capture must be labelled missing, not fabricated.
5. Inspect representative images, especially arrow endpoints and before/after
   identity. Return the HTML path, draft path and 1–3 main PageGuide citations.
   **Stop here and ask the user to approve publication.** Preparing a PR is not
   permission to publish private source/screenshots. No automatic upload/push.
6. After explicit approval of this report, run:

   ```sh
   python3 SKILL_DIR/scripts/pageguide.py pr publish REPORT_DIRECTORY \
     --approve --title 'Clear PR title' --base main --remote origin
   ```

   This checks GitHub CLI authentication, refuses stale HEAD/dirty tracked source,
   pushes the feature branch without force, publishes only the report's generated
   PNG/diff artifacts on a separate evidence branch, and creates or updates a PR.
   Existing PR prose outside PageGuide's managed markers is preserved. Use
   `--replace-body` only if the user explicitly wants the entire description replaced.
7. Return the actual PR URL and upload outcome. If authentication, permission or
   push fails, keep the local draft and explain the exact blocker. Do not claim a
   PR exists just because a local report or evidence branch was created.

## Terminal behavior

`pg pr` chooses a new local report directory automatically. It attempts to draft
an ATAM-informed structured assessment using an installed Pi/OpenCode/Codex/Claude
agent in an isolated no-tool/read-only workflow **before rendering**. Its exact
source quotes are checked; unsupported priorities are not accepted as business input. The diff may be sent to that agent's configured model
provider; `pg pr --no-agent` is the offline deterministic path. Missing agent/auth
falls back to the local evidence report. It does not give the summarizer authority
to run apps, push, or create a PR. Terminal mode cannot invent uncaptured UI states
or source-authored diagrams; provide them with --attachments or ask the agent chat
workflow to prepare them with authorization.

A preliminary text-only planning draft is available before the model call, which
has a 90-second default timeout (`--agent-timeout SECONDS`). On model failure the
renderer uses conservative source-signal candidates, explicitly marked unassessed,
with a maximum of three code previews. `--max-code-previews 0` is a text review;
`--full-code-evidence` is an explicit, potentially expensive legacy opt-in, never
an automatic recommendation. Ctrl+C preserves partial planning output, but it
cannot be published until generation completes. Unchanged pixels/notes/styles
are cached. Validated assessments are reused for the same commit, requirements,
agent and prompt, avoiding another model call on unchanged reruns. `--refresh`
bypasses both assessment and code image caches. Do not mistake slow rendering for
an unsupported command; inspect the progress stage.

`pg pr --open` opens the local HTML. It never publishes merely because a report
was opened. Use the separate `pg pr publish REPORT --approve` command after review.
Code rendering needs Pillow; the first run can install PR rendering dependencies
in the isolated PageGuide environment. `pg setup --pr --launcher` prepares these
explicitly. GitHub publication needs `gh auth login` and repository write access.

## Capture manifest

```json
{
  "head_sha": "FULL_REVIEWED_HEAD_SHA",
  "code_notes": {"src/export.py": "Explain the general code change here."},
  "items": [
    {"path": "src/export.py", "kind": "diagram", "version": "base",
     "workspace": "before-workspace.json", "note": "Original source-backed flow."},
    {"path": "src/export.py", "kind": "diagram", "version": "head",
     "workspace": "after-workspace.json", "note": "Added database node and write relationship."},
    {"path": "src/export.py", "kind": "app-screenshot", "version": "base",
     "image": "before-ui.png", "region": [100, 160, 180, 40],
     "ui_label": "Export", "note": "Actual baseline capture; describe how it was captured."},
    {"path": "src/export.py", "kind": "app-screenshot", "version": "head",
     "image": "after-ui.png", "region": [100, 160, 240, 40],
     "ui_label": "Export report", "note": "Actual changed UI capture; describe test limits."}
  ]
}
```

Paths in items must be changed files. Input file paths are relative to this JSON.
The exporter reads diagram source blobs from the exact base/head commits without
checking out either version. Both workspace roots still identify the project root;
quotes/ranges must match their respective versions. One base and one head item per
kind/file generate a paired comparison; ambiguous sets are retained separately,
not silently matched. Missing/identical captures remain explicit. Input screenshots
and graph interpretation are caller-supplied evidence, not independent test results.

## Recommended PR structure

1. What is the feature/general code change?
2. Why does it help? How do I set it up and use it?
3. Scope and actual verification results.
4. Examples at the end:
   - Code: show a concrete added/modified line and the explanation card.
   - Database: show before/after graphs and highlight added nodes/relationships.
   - App/website: show the same UI state before/after with the changed control labelled.

Use actual captures for actual outcomes. If an example is a fixture, label it
prominently. Do not use a mocked PDF total as evidence for an app UI change.

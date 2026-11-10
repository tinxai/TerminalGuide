# Curated PR evidence with ATAM-informed triage

Turn committed branch changes into a local PageGuide walkthrough with full diffs,
workspace-style code screenshots, source-linked architecture/database diagrams,
quote-checked PDF pages, and explicitly supplied app captures.
`pg pr` prepares a local draft only. After reviewing it, use the separate
`pg pr publish REPORT --approve` step to upload evidence and create/update the PR.
Generation never runs app/test commands automatically.

## Assess first; do not screenshot every diff

The default is a curated review, not an image archive. **ATAM-informed PR triage**
first identifies logical architectural/behavioral outcomes, quality-attribute
scenarios, business importance and technical risk. This is a lightweight adaptation
of [SEI ATAM](https://www.sei.cmu.edu/library/atam-method-for-architecture-evaluation/),
not a full stakeholder-led ATAM evaluation or a standard screenshot score.

- Group related implementation, caller, schema and test edits by outcome.
- Business importance is **unknown** unless explicit stakeholder ratings are
  supplied with `--requirements FILE`; risk is an authored judgment with rationale.
- Check every group's file paths and exact source quotes before accepting it.
- Select at most **three focused code images in total**, generally one per outcome.
- Prefer supplied before/after diagrams or UI captures instead of redundant code images.
- Keep every file's full textual diff and all assessed risks, even without an image.
- Show missing captures and unassessed scenarios explicitly; never fabricate them.

`triage.json` records the assessment, source anchors, selection rationale and gaps.
[Assessment schema and full methodology](../skills/pageguide/references/pr-triage.md).

```sh
pg pr --max-code-previews 0             # text review + any supplied diagrams/UI
pg pr --triage triage.json --no-agent   # use a source-checked authored assessment
pg pr --refresh                        # reassess and bypass pixel cache
pg pr --full-code-evidence              # expensive exhaustive export, explicit opt-in only
```

Unchanged focused previews are cached by diff, explanation, focus, tree and renderer
version. Validated agent assessments are reused only for the same commit, diff,
requirements, agent and prompt, with source anchors checked again. Cache reuse
never reuses stale commit provenance; citations are freshly
bound to the reviewed head. Docs/configuration and metadata-only changes normally
need only text diffs. Importance is not determined by lines changed.

## Two entry points, two outcomes

**Agent chat:** `$pg create a PR for these changes` activates the installed skill's
[PR workflow](../skills/pageguide/references/pr.md). The agent inspects the changes,
authors explanations, prepares relevant source-backed diagrams/captures, and shows
the local draft. It must ask before publication.

**Terminal:** after installing PageGuide and its launcher, type:

```sh
pg pr                  # assess logical changes first; then render curated evidence
pg pr --no-agent       # deterministic local-only path; no diff sent to a model
pg pr --open           # also open the local HTML preview
```

No output directory is required: a unique directory under `pageguide-output/` is
chosen. The report includes `draft.md`, `index.html`, and `manifest.json`. The
installed drafting agent may send the diff to its configured model provider; it
cannot execute project actions or publish. If no agent is available, a deterministic
draft is retained with conservative source-signal candidates, not an asserted
architectural evaluation. Agent chat uses `--no-agent --description FILE --triage FILE`
to supply its authored assessment without spawning a second agent.
Missing Pillow triggers isolated PR dependency setup; you can prepare it explicitly
with `pg setup --pr --launcher` (no browser download).

Generation prints elapsed-time progress for each file, screenshot page and terminal
collection. Large branches can take a minute or more to render; this is not an
instant command. Snapshot provenance is resolved once per report, with native
Linux process inspection instead of repeated `ps` calls. Agent drafting is limited
to 90 seconds by default (`--agent-timeout SECONDS` changes it); a preliminary
text-only planning draft exists before the model call. Image selection/rendering
happens afterward. Planning drafts cannot be published until generation completes. `--no-agent` skips only that model
step, not evidence rendering. Ctrl+C cancels cleanly and reports whether a complete
local draft or only partial artifacts were retained. Nothing is uploaded by cancellation.

After reviewing the text and images, explicitly approve publishing:

```sh
pg pr publish pageguide-output/REPORT --approve --title 'Describe the change'
```

Publication requires `gh auth login` and repository write permission. It refuses a
stale head or tracked uncommitted changes, pushes without force, stores only the
approved generated images/diffs on a separate evidence branch, and creates or
updates the feature branch's PR. Existing manual prose is preserved outside the
managed PageGuide section; `--replace-body` is an explicit full-description replacement.
`publication.json` records the result and supports reusing unchanged uploaded assets.
Do not use `--approve` until the user has approved source/screenshot disclosure.

## Try it

From the repository root, using Python with Pillow installed:

```sh
python3 -m pip install Pillow
python3 skills/pageguide/scripts/pageguide.py pr \
  --base origin/main --head HEAD \
  --output pageguide-output/pr-preview
```

Commit changes first: this compares **merge-base(base, head)..head**, just like a PR,
not the working tree. Use `--repo /path/to/repo` to inspect another local repository.
Fetch the base yourself when needed; generation does not change refs or checkouts.
The output directory must not already exist, to avoid overwriting earlier evidence.

Open `pageguide-output/pr-preview/index.html` in a browser (on macOS:
`open pageguide-output/pr-preview/index.html`). On a remote server, copy the output
folder to your local machine or use an SSH-forwarded local HTTP server; do not expose
private source artifacts on a public interface.

The command also prints **Walkthrough** PageGuide citation links: open one to browse
code screenshot pages and attached captures in the existing collection viewer.
Large reviews are split into collections of up to 32 captures. Open them in your
configured terminal evidence viewer, or use `pg open CITATION`. `manifest.json`
also includes separate text-diff citations and screenshot citations for every
code-image page.

### What the preview looks like

```text
PageGuide · PR change evidence
3 changed files · 1a2b3c → 4d5e6f
Committed merge-base..head only; no tests or app actions executed.

M src/widget.py
Code: captured · Behavior: not-tested
Full source diff · PageGuide citation
┌ CODE DIFF EVIDENCE / change-001 / page 1 ─────────┐
│ FILE TREE | OLD NEW SOURCE       | ANNOTATIONS  │
│ widget.py |  20     -Old label   | File note     │
│           |     20  +New label ←── explanation   │
└─────────────────────────────────────────────────┘

M src/view.py
Code: captured · Behavior: supplied-capture-not-verified
[code image] [supplied app screenshot + orange target arrow]
```

Every changed file appears in the inventory, including deleted, renamed and binary
files. Only selected outcomes get visual cards; binary metadata is never fabricated
as visual behavior. Full textual diffs remain available. Patches over 2 MiB are
refused instead of silently truncated. Exhaustive pagination is opt-in only.
Code images use a static three-pane layout: changed-file tree, syntax-accented
source with real old/new line numbers, and a bordered annotation card connected
to the changed code. Additions/removals have green/red backgrounds. Blue code
connectors are **generated annotations**, not bigarrow desktop overlays. The
images resemble the terminal workspace but are not interactive terminal captures.

## Attach local app evidence

Run your chosen test manually, capture the app, and review it for private data.
Supply an explicit JSON file (image paths are relative to this JSON):

```json
{
  "head_sha": "FULL_HEAD_COMMIT_SHA",
  "items": [
    {
      "path": "src/widget.py",
      "kind": "app-screenshot",
      "image": "widget-after.png",
      "region": [100, 90, 180, 40],
      "note": "Manually opened the local widget after the change; the new label is visible. No automated assertion was run."
    }
  ]
}
```

Get the full SHA with `git rev-parse HEAD`. Run:

```sh
python3 skills/pageguide/scripts/pageguide.py pr \
  --base origin/main --head HEAD \
  --attachments /path/to/captures.json \
  --output pageguide-output/pr-with-app-evidence
```

`region` is optional **image pixel** `[x, y, width, height]`. It adds a synthetic
orange rectangle and arrow; the untouched original is retained. Link the capture
to any changed file it illustrates. Multiple captures per file are supported.
Attachments are labelled as supplied, not independently verified test results.
The SHA binding prevents accidental reuse across commits, but cannot prove the
screenshot actually came from that build; the caller is responsible for provenance.

### Real bigarrow screenshots

Capture the screen while the real overlay is visible, following
[the live-arrow capture guide](live-arrow-evidence.md). Attach that PNG with:

```json
{
  "path": "src/widget.py",
  "kind": "real-overlay",
  "image": "widget-real-arrow.png",
  "note": "Captured the real bigarrow overlay while pointing at the changed label."
}
```

Put this item in the same SHA-bound JSON structure. Do not include `region`: real
overlay captures must not be redrawn. The command does not start bigarrow, discover
controls, or automatically capture the desktop. This works on Linux for code
rendering; the actual bigarrow integration requires a suitable macOS host.

## Architecture and database diagrams

When a change needs structural context (especially SQL, schema, migration, or
storage changes), the agent should read the diagram skill reference at
`skills/pageguide/references/diagram.md`, author a workspace with exact source
quotes and meaningful relationships, and add a `diagram` attachment:

```json
{
  "path": "src/widget.py",
  "kind": "diagram",
  "workspace": "architecture.json",
  "note": "Source-backed data flow for the changed component; authored architecture, not a runtime trace."
}
```

Set `version: "base"` and `version: "head"` on two diagram items for the same changed
file to show before/after. Author stable node IDs across the manifests; the exporter
highlights added nodes in green, removed nodes in red, changed nodes in yellow,
and lists added/removed relationships. It reads the selected committed blobs into
an isolated temporary workspace, never checks out or modifies either version.

The workspace root must match the reviewed repository. Every included source file
is read from the selected reviewed commit, and every annotation quote must exist in its cited
range. Use `kind: "database"` on actual persistent-store nodes, not on arbitrary
services. The exporter reuses PageGuide's truecolor diagram renderer and stores
both a PNG and source-linked workspace citations. Structural verification findings
are retained; unsupported edges are marked. No schema or database is queried.

The agent selects when a diagram is useful: the tool does not infer database
semantics or invent relationships merely from a filename. A diagram does not
change runtime coverage from `not-tested`.

## App/website UI changes with before/after arrows

For a real UI change, capture the same app state from the old and new versions
using an authorized test/browser workflow. Do not substitute invented screenshots.
Add two items for the same changed code file:

```json
[
  {"path": "src/export.py", "kind": "app-screenshot", "version": "base",
   "image": "before.png", "region": [100, 220, 180, 50], "ui_label": "Export",
   "note": "Describe the actual baseline capture and test limits."},
  {"path": "src/export.py", "kind": "app-screenshot", "version": "head",
   "image": "after.png", "region": [100, 220, 250, 50], "ui_label": "Export report",
   "note": "Describe the actual changed-state capture and test limits."}
]
```

Place these in the SHA-bound manifest's `items` array. Pixel bounds identify the
control, not screen coordinates. The output contains both full captures and a
focused UI comparison using the shared labelled orange-arrow style. Identical
capture hashes are explicitly reported. Screenshots are caller-supplied evidence,
not independent proof that the application passed tests. No baseline capture means
no before/after claim; include the after-state only and explain what is missing.

## PDF changes with arrows

For a changed committed PDF, attach a passage from either the head or the PR merge
base. The exporter reads the exact PDF bytes from Git, checks the quote on the
specified page, highlights it, and uses the shared web-callout layout: a large
orange label, black-outlined target, and thick outlined bent arrow. Every full-page
export has a prominent BEFORE/AFTER header and the exact selected quote.

```json
{
  "path": "reports/result.pdf",
  "kind": "pdf-page",
  "version": "head",
  "page": 2,
  "quote": "Exact updated passage from the PDF",
  "note": "The updated report contains this passage."
}
```

To show before/after, supply two items: `version: "base"` with the original quote
and `version: "head"` with the new quote. Base means the merge base, not the current
base-branch tip. Pages are one-based. Missing or ambiguous quotes fail rather than
guessing; set `occurrence` when deliberately selecting a repeated passage. This
verifies passage location, not that the passage is newly added or semantically correct.
When a file has exactly one base and one head passage, a focused comparison image
shows both selected quotes and their labelled arrows. Identical selected quotes
are explicitly reported as `same-selected-quote`, not presented as a text change.
Both full original pages remain available. An optional `callout_label` overrides
the default `BEFORE: <quote>` / `AFTER: <quote>` sign text.

For code that generates a PDF, use a changed code path and an explicit local
`pdf` filename. Such PDFs are labelled caller-supplied, not proven to come from
that build. Original pages, marked images, PDF hashes and native PDF citations
are retained. Scanned/image-only PDFs require separate reviewed screenshot/region
captures; no automatic OCR is performed.

PDF rendering requires optional PyMuPDF in the interpreter running `pg pr`:

```sh
python3 -m pip install 'PyMuPDF>=1.24'
```

All attachment kinds go in the same `items` array and use the same exact
`head_sha` binding. Workspace/PDF paths are relative to that attachment JSON.

## Plain-language code annotations

Optionally add a `code_notes` object alongside `head_sha` and `items`:

```json
{
  "head_sha": "FULL_HEAD_COMMIT_SHA",
  "code_notes": {
    "src/widget.py": "Explain the behavior changed by this file in plain language."
  },
  "items": []
}
```

These agent-authored file notes appear in the right-hand annotation cards. Each
note is limited to 280 characters; it is an explanation, not an independently
verified claim. Without a note, the card reports the page's added/removed counts.

## Prompt your agent

```text
$pg Prepare local PR evidence for this branch against origin/main.
First use ATAM-informed triage to identify the significant architectural outcomes,
quality attributes, scenarios and risks. Keep business importance unknown unless
I supply priorities. Retain every file's full diff, but choose no more than three
focused code previews. Write concise explanations for selected outcomes.
For architecture/database changes, use the PageGuide diagram skill to author
source-linked diagrams. For PDF changes, attach quote-checked before/after pages
with arrows when available. Do not invent diagrams, quotes, or successful tests.
Do not run app actions or upload anything. Mark runtime behavior as not tested.
Return the HTML preview location and PageGuide citations.
```

If you want app evidence too, name the app/test and explicitly authorize the desired
local action/capture. Ask the agent to attach it with an accurate observation note;
never treat a rendered code screenshot as proof the app passed a test.

## Scope and limitations of this first milestone

- Evidence generation uses local Git refs; direct GitHub PR URL resolution is not
  implemented. Publication uses the current feature branch and approved local report.
- Optional installed-agent drafting generates reviewable prose only; it does not
  verify runtime behavior. Use --no-agent to avoid model calls.
- No automatic tests, semantic PDF diffing, video recording, or app discovery.
  Before/after PDF passages must be explicitly selected; architecture diagrams
  must be authored with the diagram skill rather than inferred automatically.
- Commit IDs and patch hashes make the capture identifiable; there is no continuous
  staleness watcher. Regenerate into a new directory after changing commits.
- Artifacts and PageGuide snapshots contain source code/screenshots. Review before
  sharing. PageGuide snapshots are stored separately in its normal local state store.
- If generation fails after starting, a partial directory/snapshots may remain.
  Only reports with a completed `manifest.json` and `index.html` should be used.

Assessment/selection/cache: `skills/pageguide/scripts/pr_triage.py`.
Implementation: `skills/pageguide/scripts/pr_evidence.py`; static code/diagram image
rendering: `pr_render.py`; shared-style PDF callouts/comparisons: `pr_callout.py`;
optional diagram/PDF adapters: `pr_visuals.py` (all in
`skills/pageguide/scripts/`). CLI dispatch: `pageguide.py`; tests:
`tests/test_pr_evidence.py`.

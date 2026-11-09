# PR change evidence: first preview

Turn committed branch changes into a local PageGuide walkthrough with full diffs,
workspace-style code screenshots, source-linked architecture/database diagrams,
quote-checked PDF pages, and explicitly supplied app captures.
Nothing is uploaded, no PR is created by this command, and no app/test commands run.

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

Every changed file has a card, including deleted, renamed, and binary files. Binary
cards show Git's metadata/notice, not a fabricated visual diff. Long text diffs are
wrapped and paginated; patches over 2 MiB are refused instead of silently truncated.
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

The workspace root must match the reviewed repository. Every included source file
must match the head commit, and every annotation quote must exist in its cited
range. Use `kind: "database"` on actual persistent-store nodes, not on arbitrary
services. The exporter reuses PageGuide's truecolor diagram renderer and stores
both a PNG and source-linked workspace citations. Structural verification findings
are retained; unsupported edges are marked. No schema or database is queried.

The agent selects when a diagram is useful: the tool does not infer database
semantics or invent relationships merely from a filename. A diagram does not
change runtime coverage from `not-tested`.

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
/pageguide Create local PR evidence for this branch against origin/main using
pg pr. Account for every changed file and show workspace-style code screenshots
with file trees and annotation cards. Write concise code_notes for important files.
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

- Local Git refs only; GitHub PR URL resolution is not implemented yet. Check out
  the branch locally and pass its base/head refs.
- No AI explanation generation: cards show file status, exact diffs, and honest
  coverage labels rather than inferred behavior claims.
- No automatic tests, semantic PDF diffing, video recording, or app discovery.
  Before/after PDF passages must be explicitly selected; architecture diagrams
  must be authored with the diagram skill rather than inferred automatically.
- Commit IDs and patch hashes make the capture identifiable; there is no continuous
  staleness watcher. Regenerate into a new directory after changing commits.
- Artifacts and PageGuide snapshots contain source code/screenshots. Review before
  sharing. PageGuide snapshots are stored separately in its normal local state store.
- If generation fails after starting, a partial directory/snapshots may remain.
  Only reports with a completed `manifest.json` and `index.html` should be used.

Implementation: `skills/pageguide/scripts/pr_evidence.py`; static code/diagram image
rendering: `pr_render.py`; shared-style PDF callouts/comparisons: `pr_callout.py`;
optional diagram/PDF adapters: `pr_visuals.py` (all in
`skills/pageguide/scripts/`). CLI dispatch: `pageguide.py`; tests:
`tests/test_pr_evidence.py`.

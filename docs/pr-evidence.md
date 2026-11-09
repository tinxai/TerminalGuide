# PR change evidence: first preview

Turn committed branch changes into a local PageGuide walkthrough with full diffs,
code screenshots with orange arrows, and optional explicitly supplied app captures.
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
│ →  6  -title = "Old label"                       │
│ →  7  +title = "Clearer label"                   │
└─────────────────────────────────────────────────┘

M src/view.py
Code: captured · Behavior: supplied-capture-not-verified
[code image] [supplied app screenshot + orange target arrow]
```

Every changed file has a card, including deleted, renamed, and binary files. Binary
cards show Git's metadata/notice, not a fabricated visual diff. Long text diffs are
wrapped and paginated; patches over 2 MiB are refused instead of silently truncated.
Orange code arrows are **generated annotations**, not bigarrow desktop overlays.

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

## Prompt your agent

```text
/pageguide Create local PR evidence for this branch against origin/main using
pg pr. Account for every changed file and show code diff screenshots with arrows.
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
- No automatic tests, before/after pairing, video recording, or app discovery.
- Commit IDs and patch hashes make the capture identifiable; there is no continuous
  staleness watcher. Regenerate into a new directory after changing commits.
- Artifacts and PageGuide snapshots contain source code/screenshots. Review before
  sharing. PageGuide snapshots are stored separately in its normal local state store.
- If generation fails after starting, a partial directory/snapshots may remain.
  Only reports with a completed `manifest.json` and `index.html` should be used.

Implementation: `skills/pageguide/scripts/pr_evidence.py`; CLI dispatch:
`skills/pageguide/scripts/pageguide.py`; tests: `tests/test_pr_evidence.py`.

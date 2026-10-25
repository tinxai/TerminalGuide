# Session handoff: continue PageGuide on your Mac

Prepared on October 25, 2026 for:

```text
/Users/tinnguyen/Downloads/FINAL_IDEAS/pageguide_plugin/
```

## Download the complete checkout

Run on your Mac, using your normal GitHub authentication:

```sh
mkdir -p /Users/tinnguyen/Downloads/FINAL_IDEAS
git clone --branch codex/skim-pdf-evidence \
  https://github.com/tinxai/pageguide_terminal.git \
  /Users/tinnguyen/Downloads/FINAL_IDEAS/pageguide_plugin
cd /Users/tinnguyen/Downloads/FINAL_IDEAS/pageguide_plugin
```

Cloning creates the target directory and safely refuses to overwrite an existing
nonempty directory. This is the repository root: demo paths start at
`examples/` or `demo_tasks/`, without the old server's `pageguide_terminal/` prefix.

## What is included

| File or folder | Purpose |
| --- | --- |
| [CHAT.md](CHAT.md) | Readable export of this session's user/assistant messages through the export checkpoint |
| [images/](images/) | The seven user-uploaded images from the exported chat |
| [export-manifest.json](export-manifest.json) | Export date, message/image counts and export scope |
| [demo_tasks/](../../demo_tasks/) | Original small task-list code example and annotations |
| [examples/harness/](../../examples/harness/) | Multi-file request-processing walkthrough |
| [examples/architecture/](../../examples/architecture/) | Source-linked architecture diagram |
| [examples/slides/](../../examples/slides/) | Editable PowerPoint, PDF export and reproducible slide generator |
| [examples/papers/](../../examples/papers/) | Original 23-page paper, full highlighted PDF, notes and Mac launcher |

The chat export is a reading/handoff document, not a runnable agent session
database. It includes conversation messages and user images. System/developer
instructions, internal reasoning, raw tool traces, injected skill descriptions
and runtime context are excluded. Historical paths and citations remain as
written so the transcript accurately records the discussion.

## Current development state

The download branch is **`codex/skim-pdf-evidence`**. It contains:

- All features in remote `main` through `b21dac4` (PR #18), including the
  collaborator's animated GIF evidence support.
- `6d0d2db`: full-page slide views and terminal PDF browsing with native
  coordinate-based highlights, saved source PDFs and bounded page rendering.
- `a35326c`: Skim export and Mac launcher, including the **X Skim** control.
- `a5fa337`: merge of current `main` into this branch, resolving the shared
  image-viewer changes while preserving GIF, PDF and Skim behavior.

The PDF-reader/Skim feature branch has **not been merged into `main`**. This
handoff does not change remote `main`. The full combined suite passed **206 tests**
on Linux with PyMuPDF and Pillow installed. Actual Skim launch/page selection
needs a Mac test; the export itself has been checked for selectable text,
native highlight annotations, all 23 pages and the original PDF's unchanged hash.

The older local branch name `codex/full-slide-evidence` has no separate feature
commit: its work was committed in `codex/terminal-pdf-reader`, then inherited by
this Skim branch. Use this download branch for the complete implementation.

## Install on the Mac

Install Skim separately. Then, from the repository root:

```sh
python3 -m venv ~/.local/share/pageguide-pdf-venv
~/.local/share/pageguide-pdf-venv/bin/pip install 'PyMuPDF>=1.24' 'Pillow>=10'
python3 install.py --skill-dir ~/.agents/skills/pageguide \
  --image-python ~/.local/share/pageguide-pdf-venv/bin/python --herdr
```

The `--herdr` option requires Herdr to be installed and available on PATH.
Omit it if you only need the CLI export workflow. Ensure `~/.local/bin` is on
PATH for the `pg` command, or invoke the installed `pageguide.py` with the PDF
environment's Python. See the main [README](../../README.md) for other agents.

The skill remains **`$pg`** in Codex. This does not add a native `/pg` slash
command to Codex. Creating citations and opening their pane should use the
interpreter above: PyMuPDF enables PDF browsing and Pillow accelerates images.

## Try the portable Skim demo first

You can open `examples/papers/pageguide-highlighted.pdf` directly in Skim.
It contains six native evidence highlights on pages 4, 5 and 6, with explanation
notes and evidence bookmarks. To open at the screenshot-annotation passage:

```sh
osascript examples/papers/open-in-skim.applescript \
  "$PWD/examples/papers/pageguide-highlighted.pdf" 6
```

The path is passed as data to AppleScript. Skim must be installed; macOS may
ask for Automation permission on first use. Verify that it opens at PDF page 6,
the pink highlight is visible, text stays selectable, and all 23 pages remain.
The export is a PDF with native highlights, not a screenshot document.

## Regenerate evidence on this machine

Historical `https://pageguide.invalid/evidence/...` URLs refer to snapshots
saved on the Linux server. Git cloning alone does not copy that private runtime
store. Do not reuse those historical URLs as Mac evidence. Run `$pg` again to
create new Mac-local citations:

```text
$pg explain examples/papers/pageguide.pdf. Explain how the system works, highlight supporting passages on the full PDF pages, and group the explanation and evidence in one pane. Open the highlighted PDF in Skim.
```

Other useful examples:

```text
$pg explain examples/slides/pageguide-demo.pdf. Explain the flow on slide 2 and terms on slide 3. Show full slides with highlights in one evidence pane.
```

```text
$pg explain how examples/harness/main.py, runner.py and tools.py process a request. Use file tabs, annotations and a linked execution-flow diagram.
```

```text
$pg find where tasks are created in demo_tasks/app.py and demo_tasks/tasks.py. Explain the flow briefly and cite exact lines.
```

For a new Mac-local PDF citation, **X Skim** in the evidence pane exports the full
selected PDF with all related collection highlights and opens its cited page.
The standalone command is:

```sh
~/.local/share/pageguide-pdf-venv/bin/python \
  ~/.agents/skills/pageguide/scripts/pageguide.py pdf skim 'NEW_MAC_CITATION_URL' \
  -o pageguide-output/skim-paper --open --json
```

Use a new output directory. Ordinary CLI export works on Linux too when
`--open` is omitted. Skim opening itself is macOS-only.

## Reader behavior and remaining work

- **N/P** switches evidence items; **{ / }** or Page Up/Down with image focus
  browses PDF pages; **E** returns to the selected cited page.
- **C** shows the cited passage crop, **V** fits the current full page, **O**
  compares the original, and **T** shows the selected citation's extracted text.
- Full-page PDF images can look fragmented when reduced to a small terminal
  canvas. Skim addresses reading quality by rendering the PDF itself. A terminal
  fit-to-width/column mode and sharper zoom re-rendering remain future work.
- Direct `.pptx` import is not implemented. The slide demo works through its
  exported PDF and explicit `pdf cite --slides` mode.
- Native Skim opening is implemented through AppleScript, but has only been
  invoked through mocked Mac calls in Linux tests. Validate it on the Mac before
  merging this feature branch into `main`.
- Earlier browser/cart captures and native evidence snapshots are local runtime
  artifacts, not part of this Git checkout. Fresh captures should be generated
  for a new task, especially for changing prices, inventory and delivery ZIPs.

To continue in a new coding-agent session, ask it to read this file and
[CHAT.md](CHAT.md), inspect the current branch, and continue the Mac Skim test.

## Validation

```sh
~/.local/share/pageguide-pdf-venv/bin/python -m unittest discover -s tests -p 'test_*.py'
```

The merge validation checked GIF playback, PDF paging, collection navigation,
coordinate highlights, unchanged source PDFs, native export notes, and Skim
launcher arguments. This does not substitute for the live macOS app test.

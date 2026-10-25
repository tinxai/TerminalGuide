# 🍊 PageGuide Terminal

**Find information in terminal output. Understand the jargon in AI answers.**
PageGuide pairs source lines with numbered, colored explanations so you can
check what an assistant means without losing the original context.

**Using Codex inside Herdr? Ctrl-click a PageGuide citation to open its evidence
in a terminal overlay in the same workspace. No browser or HTML file is needed.**
The standalone HTML viewer remains available as an optional export.

For this development session's conversation, uploaded images, portable PDF
demos and Mac setup steps, see the [session handoff](session/README.md).

## Evidence previews inside Herdr

Requires Herdr 0.9.3+, Python 3.9+, and Linux or macOS. Run this inside a
Herdr terminal from your own clone. Installing the Codex skill alone does not
register the evidence overlay, and links copied from someone else's conversation
will not work: generate new citations on your own machine.

For the complete Codex, Pi, Claude Code, CLI, PATH, and Herdr setup:

~~~sh
./setup.sh
export PATH="$HOME/.local/bin:$PATH"
herdr plugin list
pageguide cite examples/terminal.log --annotations examples/annotations.json
~~~

Setup also configures Pi to use regular TUI mode with OSC 8 hyperlinks enabled;
this lets Herdr receive ordinary Ctrl-clicks instead of Pi fullscreen mode
capturing them. It preserves unrelated Pi settings. Fully restart Pi afterward,
or pass `--no-pi-config` to keep your existing Pi display mode.

The lower-level `sh install.sh --herdr` remains available for a Codex-only
installation that does not edit shell startup files. See
[Herdr evidence troubleshooting](troubleshooting.md) if a link is visible
but its overlay does not open.

The installer registers the `pageguide.evidence` plugin and its link handler.
**Hold Ctrl and click a generated citation URL** (also Ctrl on macOS).
Herdr intercepts the link and opens the saved source and explanation in an
overlay. Press **q** or **Escape** to close it and return to your conversation.
Use **n/p** for next/previous callout, arrows or Page Up/Down to scroll,
**Ctrl+/** to toggle search, and **e** to return to the cited evidence. Cited lines are
bold and marked with `>`; left/right scroll long lines horizontally.

### Code and log walkthrough

The code/log evidence pane combines a citation overview with source and explanation
views, inspired by the overview and detail interactions in
[ParallelPilot](https://arxiv.org/abs/2609.33113). It browses the citations in
one saved snapshot; it does not monitor live agents or infer task status.

- **See code locations:** at 100 columns or wider, outlined annotation cards
  use matching colors and routed arrows that point to exact source
  lines. Other visible citations receive their own matching color and card.
- **Select evidence:** click an annotation card or use **n/p**. Press **c** to
  focus the full citation index, then use **Up/Down** to move through evidence.
  **Right** returns focus to the source; **Left** returns to the open index.
- **Move between evidence:** **Tab** selects the next annotation and
  **Shift+Tab** selects the previous one. **n/p** remain available as aliases.
- **Read the explanation:** **v** switches between source and the full,
  scrollable explanation with exact quote and snapshot metadata.
- **Track your review:** **r** toggles reviewed, **f** toggles flagged. Counts
  update at the top. Marks last only until the pane closes and represent your
  reading progress, not a correctness verdict. The saved evidence stays unchanged.
- **Find text:** **Ctrl+/** toggles search; **Enter** moves to the next match and **Cmd+Enter** moves to the previous match.
- **Navigate:** arrows move one step; **Shift+Up/Down** moves by a page in the
  source or five entries in the citation index, while **Shift+Left/Right** moves
  horizontally by half a pane; Page Up/Page Down scroll by a page; **e** returns
  to cited source; **q/Esc** closes. Click **▲ UP/▼ DOWN** for reliable mouse
  scrolling when the host does not forward the wheel. Click **COPY** on a card
  (or press **y**) to copy its explanation and exact source lines.

In Codex, use the same skill invocation:

~~~text
$pg explain examples/terminal.log with evidence citations
~~~

When the Herdr plugin is enabled, the skill now produces inline evidence
citations by default. A citation can appear as `[1]` beside the explanation.
This uses **Ctrl-click**, not hover; Herdr's plugin API exposes link activation,
not arbitrary pointer-hover callbacks. It works in Herdr's terminal surface,
not in every app that can display a Codex conversation.

The `https://pageguide.invalid/evidence/...` URLs are local routing markers,
not hosted pages. The plugin never fetches them. Without the enabled link
handler, opening one in a browser will not work. Test registration with
`herdr plugin list`. For an existing skill-only install, link the actual folder:

~~~sh
herdr plugin link "$HOME/.agents/skills/pageguide"
~~~

If you installed with a custom `--skill-dir`, use that directory instead.
That folder must contain the updated `herdr-plugin.toml` and scripts. For a
fresh install use `sh install.sh --herdr` instead. You can also register a
checkout directly with `herdr plugin link /absolute/path/to/skills/pageguide`.
Linked directories must remain on disk. To remove the integration without
deleting snapshots: `herdr plugin unlink pageguide.evidence`.

Snapshots store the normalized source, annotations, capture time, and source
SHA-256 under `${XDG_STATE_HOME:-$HOME/.local/state}/pageguide/evidence`.
They are local to this user and machine, written with owner-only permissions,
and retained until you delete them. Keep the same XDG_STATE_HOME in the agent
and Herdr server if you customize it. Source edits do not change old citations.
The viewer checks the source hash and annotation ranges before opening.
Do not share a citation as though it were a public URL: another machine will
not have its snapshot. Generate an HTML export when you want a portable file.

For troubleshooting or a terminal without Herdr, print an excerpt directly.
Replace `CITATION_URL` with the complete generated URL; it is not a literal
command argument:

~~~sh
python3 skills/pageguide/scripts/herdr_integration.py show 'CITATION_URL' --plain
~~~

For an explicitly requested direct open, focus the intended Herdr pane and run:

~~~sh
python3 skills/pageguide/scripts/herdr_integration.py open 'CITATION_URL' --target-pane "$HERDR_PANE_ID"
~~~

The helper verifies the target is focused because Herdr overlays use the active
pane. It does not trust daemon-inherited pane IDs or switch to another project.

Inspired by [PageGuide's grounded web assistance](https://pageguide.github.io/)
and adapted from the author's local Claude Code PageGuide pane.

## Citations missing or not opening?

First run the commands in **Evidence previews inside Herdr** above.
`herdr plugin list` must show `pageguide.evidence` as **enabled**. The `cite`
command prints fresh URLs backed by snapshots on your machine. Ctrl-click one
of those URLs in Herdr; press q or Escape to close the evidence overlay.

| Symptom | What to check |
| --- | --- |
| No citations in the assistant response | Run Codex inside Herdr with the plugin enabled, then request a fresh `$pg` explanation. Existing responses are not rewritten. |
| `herdr` command unavailable | The native overlay requires Herdr 0.9.3+. A skill installation cannot add the overlay to other terminal apps. |
| Plugin absent | Run `sh install.sh --herdr`; plain `sh install.sh` installs only the skill and CLI. |
| Clicking opens a browser or fails | Use Ctrl-click inside Herdr and check that the plugin is enabled. `.invalid` URLs are local plugin links, not websites. |
| Snapshot missing | Generate a new citation locally. Links from a friend's chat point to files on their machine. Herdr and the helper need the same user and snapshot storage. |
| `$pg` unavailable or old behavior | Restart Codex after installing; check for an older PageGuide copy in a custom skill directory. |

If a freshly generated link still fails, include your Herdr version, operating
system, `herdr plugin list` output, and the error text in a bug report. You can
check the snapshot independently with the `show CITATION_URL --plain` command
above. Do not use another person's citation as an installation test.

## What you get

- **Find:** literal search across a log or source file, with exact line numbers
  and surrounding context. Ask Codex natural-language questions to find and
  interpret relevant evidence.
- **Explain:** plain-language, contextual explanations written by Codex, plus
  a small offline glossary of common programming and AI terms.
- **Guide:** numbered code callouts, native Herdr evidence overlays, and an optional HTML report
  with colored source regions, clickable notes, search, and a glossary.
- **Capture:** explicitly run a command, save its combined output, and preserve
  its exit status.
- **Semantic diff:** explain the intent, important behavior changes, risks, and
  useful checks for the current Git diff. Add `--watch` to refresh after saves.

Terminal runtime: Python **3.9+**, no pip packages, no API key, no background service.
Website automation optionally requires Playwright and Chromium.

## Watch a semantic Git diff

Run this inside any Git repository after installing PageGuide and authenticating
at least one supported coding agent:

~~~sh
pg diff --watch
~~~

PageGuide watches every file in the ordinary unstaged Git diff plus untracked
files. Each settled file change regenerates an exhaustive **CHANGES** list with
at least one explanation bullet per active file and highlighted line evidence.
Running `git add` removes that file from the active snapshot, so it simply
disappears from the next list. Starting watch mode clears old terminal
output, explains every file already in the diff, and replaces the view after each
settled edit so only the current diff remains. Pass `--no-clear` to append lists
instead. Each highlighted `(Lx-Ly)` reference is a Ctrl-clickable link to those
exact diff lines. Press Ctrl-C to stop; no session summary is generated unless the
user separately requests one. Citations stay inline with hanging-indented bullets;
PageGuide does not duplicate them in a large evidence footer. Bullets have extra
vertical spacing, and each evidence overlay shows only that citation's focused
explanation rather than the complete list. Multi-file diffs render as separate,
color-coded stacked file cards with labelled dividers and spacing between files.
Every bullet also shows deterministic
green `+N` and red `-N` counts calculated from its cited diff range. Git collection is performed
locally and identically on every refresh. PageGuide automatically uses the active
coding agent when detectable, otherwise the first installed agent in this order:
Pi, OpenCode, Codex, then Claude Code. The request is non-interactive and isolated;
the agent receives the finished line-numbered diff and instructions not to use tools.
A visible loading indicator reports the selected agent, number of diff changes
(patch hunks), affected-file count, and elapsed time while generation runs.

Useful variants:

~~~sh
pg diff --once                        # one semantic snapshot
pg diff --watch --path src            # only changes under src
pg diff --watch --debounce 2          # wait longer after rapid saves
pg diff --watch --no-clear            # preserve output from an earlier session
pg diff --watch --agent codex         # explicitly select an installed agent
pg diff --once --no-cache             # force a fresh explanation
~~~

Explanations are cached locally by the SHA-256 digest of the exact diff, selected
agent, model, and prompt version. Returning to an identical change loads the prior
explanation immediately; any byte-level diff change causes a fresh request. Use
`--no-cache` to bypass it. Large diffs are capped at 2 MiB. Select an agent with
`--agent pi|opencode|codex|claude`, use `--executable PATH` for a custom binary,
or set `PAGEGUIDE_PI`, `PAGEGUIDE_OPENCODE`, `PAGEGUIDE_CODEX`, or
`PAGEGUIDE_CLAUDE`. `--model` is passed to the selected agent. OpenCode additionally
selects an authenticated fast model when no model is specified, then falls back to
its normal default if that model is unavailable.

## Install in Codex

Supported installer targets: macOS and Linux. Run these commands in your own
terminal with access to your Codex user directories.

**For clickable terminal evidence, add `--herdr` to the install command in any
of the methods below**, for example `sh /tmp/pageguide-install.sh --herdr`.
Without that option, these commands install the skill and CLI only. After
installation, follow **Evidence previews inside Herdr** to verify registration
and generate your own test citation.

### This repository is private

Authenticate GitHub CLI first, then clone and install:

~~~sh
gh auth login
gh repo clone tinxai/pageguide_terminal
cd pageguide_terminal
sh install.sh
~~~

Already authenticated? Skip gh auth login. Alternatively clone with your
normal authenticated Git credentials and run sh install.sh.

### Install via curl while the repository is private

Requires an authenticated GitHub CLI, curl, git, and Python 3.9+.
Download the script, review it, then run it:

~~~sh
curl -fLsS \
  -H "Authorization: Bearer $(gh auth token)" \
  -H "Accept: application/vnd.github.raw+json" \
  https://api.github.com/repos/tinxai/pageguide_terminal/contents/install.sh \
  -o /tmp/pageguide-install.sh
less /tmp/pageguide-install.sh
sh /tmp/pageguide-install.sh
~~~

The bootstrap clones the same private repository using gh. Do not paste your
GitHub token into a command, a report, or an issue.

If the repository is made **public**, the shorter command works:

~~~sh
curl -fLsS https://raw.githubusercontent.com/tinxai/pageguide_terminal/main/install.sh \
  -o /tmp/pageguide-install.sh
sh /tmp/pageguide-install.sh
~~~

The unauthenticated raw URL does **not** work while the repository is private.
These bootstrap commands track main; for a reproducible installation, clone and
check out a reviewed commit before running install.sh.

### What the installer changes

- Copies the self-contained skill to ~/.agents/skills/pageguide.
- Installs the pageguide launcher in ~/.local/bin.
- Does not change Codex configuration or your shell startup files.
- Updates an existing installer-managed copy; refuses to replace unrelated files.
- Does not modify your existing Claude Code plugin.

If pageguide is not found in your shell:

~~~sh
export PATH="$HOME/.local/bin:$PATH"
pageguide --version
~~~

Add that export to your shell configuration if you want it to persist.
Custom destinations:

~~~sh
sh install.sh --skill-dir "$HOME/.codex/skills/pageguide" --bin-dir "$HOME/bin"
~~~

The default uses the user skill location documented in
[Codex skill discovery](https://developers.openai.com/codex/skills/).
In Codex, select PageGuide through /skills or type $pg.
If it does not appear, restart Codex.

The agent skill is named `pg`; the shell command remains `pageguide`.

## Use it in Codex

~~~text
$pg find why the command failed in ./build.log

$pg explain the jargon in your last answer, with examples

$pg walk me through ./src/agent.ts with numbered callouts
~~~

Codex reads the source, writes contextual annotations, validates the quoted
evidence, and generates native evidence citations when the Herdr plugin is
enabled, or an HTML report otherwise. It also explains the source directly
in the conversation.

**Compatibility:** the original Claude plugin registers /pageguide and uses
Claude-specific UI pane APIs. Those APIs do not run inside Codex. This version
uses a Codex skill, a Herdr terminal plugin, and an optional browser report. It does not
patch Codex's terminal UI or register a new native slash command. The original
plugin's code-callout fields (start_line, end_line, label, note) are accepted.
The original PNG image pane is not included in this first Codex version.

## Try the included example

From a clone of this repository:

~~~sh
pageguide guide examples/terminal.log --annotations examples/annotations.json

pageguide view examples/terminal.log \
  --annotations examples/annotations.json \
  --title "Understand a retry" \
  -o /tmp/pageguide-demo.html --open
~~~

Or run the helper without installing:

~~~sh
python3 skills/pageguide/scripts/pageguide.py view examples/terminal.log \
  --annotations examples/annotations.json -o /tmp/pageguide-demo.html --open
~~~

The report shows the source on the left and colored explanation cards on the
right. Click a card to highlight its lines. Use the Jargon tab to find definitions
and jump to their occurrences. Search with /, then Enter or Shift+Enter to move
through matching lines. Esc clears search. On narrow screens the panels stack.

**Preview evidence without losing your place:** hover over a numbered
“Preview evidence” citation to see the saved source excerpt, line numbers,
highlighted quote, and two nearby context lines on each side. The preview uses
the report's embedded snapshot, so later edits to the original file do not change
its evidence. It is a text snapshot, not a screenshot of the terminal.

Click or tap a citation to keep its preview open. Choose **Jump to source** to
highlight the full range. Keyboard users can Tab to a citation, press Enter to
keep it open, or press Down Arrow to enter its controls. Escape, the close button,
or a click outside dismisses it. Large ranges show at most 100 preview lines;
the full source remains available. These previews work inside PageGuide HTML
reports, not on native file links in the coding agent's chat UI. Regenerate old
reports with the updated renderer to get this feature.

On a remote/headless host, omit --open and download the HTML file to open locally.
There is no server or port to expose.

## Keep one answer and all its evidence in one pane

For an answer supported by several PDF passages, web pages or screenshot
observations, `$pg` can create an **evidence collection**. Every citation opens
the same collection with the clicked source selected:

- The explanation and its clickable source numbers stay beside the image.
- Evidence tabs and a list switch between PDF passages, web screenshots and
  visual observations. Each item keeps its source URL, highlight, original,
  crop, zoom and reading position.
- **S Note** uses the code viewer's rounded annotation cards with exact quotes
  and COPY. **R/F** tracks reviewed or flagged items while the pane is open.
- **N/P** or **[ / ]** navigates evidence; **A** shows the answer, **L** lists
  sources, **T** reads captured text and **Q** closes. Narrow panes use a drawer
  and tabs so the image remains available.

Ask:

```text
$pg explain how this paper's system works, using one evidence collection with the explanation and all supporting highlighted passages.
```

For web research:

```text
$pg find the project's installation instructions and source repository. Keep the answer and both screenshot evidence items in one pane.
```

The CLI groups already saved evidence without fetching pages or generating
another model answer:

```sh
pg collection answer-evidence.json --json
```

The manifest has `version: 1`, `title`, `items` with unique IDs and saved citation
URLs, and `answer` claims with `text` and referenced evidence IDs. Use the new
collection URLs in the response. Captures are embedded and survive deletion of
the originals; image pixels are verified on demand before display. See the
[collection authoring reference](../skills/pageguide/references/collections.md)
for the schema, controls and limits. Existing separate citations remain separate
until a collection is explicitly generated.

## Highlight evidence inside a paper or PDF

`$pg explain this paper` can cite the supporting passage **highlighted on the
paper page**, rather than returning an unmarked screenshot. New citations open
on the full highlighted page in the terminal evidence pane. **O** compares the original
page; **V** returns to the full highlighted page; **C** toggles the crop.

PDF highlighting needs an optional isolated dependency:

```sh
python3 -m venv ~/.local/share/pageguide-pdf-venv
~/.local/share/pageguide-pdf-venv/bin/pip install 'PyMuPDF>=1.24' 'Pillow>=10'
source ~/.local/share/pageguide-pdf-venv/bin/activate
pg pdf cite paper.pdf --page 6 \
  --quote 'A dedicated evidence annotator call then receives the current screenshot' \
  --label 'Visual evidence annotator' \
  --note 'A separate model call uses the screenshot to locate visual evidence.' \
  --source-url https://arxiv.org/pdf/2604.23772 \
  -o pageguide-output/paper-passage-1 --json
```

A PDF URL can replace `paper.pdf`. Page numbers are one-based PDF pages. The
helper matches actual text coordinates, preserves the original PDF and saves a
separate one-page `highlighted-page.pdf` with native highlights. Multiple matches
require `--occurrence N` or a more specific quote. Missing text fails rather than
guessing; scanned PDFs need OCR, which this helper does not perform. Earlier
citations retain their old pixels, so generate fresh links for highlighted
evidence. See the [PDF workflow](../skills/pageguide/references/pdfs.md).

To read the saved PDF inside the evidence pane, configure its interpreter too:

```sh
python3 install.py --skill-dir ~/.agents/skills/pageguide \
  --image-python ~/.local/share/pageguide-pdf-venv/bin/python --herdr
```

**Page Up/Down** with image focus, **{ / }**, or **Prev page / Next page**
browses the original document. **E Cited page** returns to the selected evidence;
**N/P** still switches evidence items. Citation highlights are drawn directly
on the corresponding PDF pages. Pages render locally on demand with a bounded
cache; the full PDF is stored once by hash rather than copied into every
citation. The source PDF remains unchanged. **T** reads the selected citation's
text; the page indicator identifies when you browse a different page.
Older snapshots retain their saved images; generate new citations for browsing.

## Read PDF evidence in Skim on a Mac

On macOS, **X Skim** in the PDF evidence pane opens a full PDF copy at the cited
page. It includes native highlight annotations, explanation notes and evidence
bookmarks. Skim renders the PDF text directly, so reading does not depend on
scaling a terminal screenshot. The original file and saved citations are preserved.

For an explicit export or open:

```sh
~/.local/share/pageguide-pdf-venv/bin/python \
  ~/.agents/skills/pageguide/scripts/pageguide.py pdf skim 'CITATION_URL' \
  -o pageguide-output/skim-paper --open --json
```

Use an actual citation generated on that machine and a new output directory.
The existing PDF setup above installs PyMuPDF and selects the pane interpreter.
Skim must be installed separately. macOS may request Automation permission.
The exported `pageguide-highlighted.pdf` contains the full document with selectable
text, not a page image; collection exports include all cited passages for the
selected PDF. When **X Skim** is used repeatedly within one pane, the same export
is reused and Skim changes to the newly selected citation's page.

Without `--open`, the command also exports on Linux for later transfer. This
checkout's tests verify native annotations, text, page numbers and launcher
arguments; launching Skim itself requires macOS validation. See the
[Skim workflow](../skills/pageguide/references/pdfs.md#skim-on-macos).

## Explain a process across several files

A **code workspace** opens a repository explanation in one evidence pane:

- File tabs switch between the selected files and retain each file's scroll and
  search position.
- A directory tree on the left highlights annotated files and dims context files.
- **G Diagram** shows a responsive, multi-column component map with source-linked
  cards and connector arrows. Click a node (for example, a database) to open its
  file, exact highlighted lines and annotation. Click an outgoing link to open
  its target. Directional arrows move between the nearest visible components;
  **Enter** opens the selected component. **G** returns to the diagram and **L**
  switches to the text outline. Large diagrams start as a full-canvas compact
  dashboard with subsystem rectangle regions and a grouped pipeline sidebar. The
  16-component demonstration uses a 4×4 grid. Nearby and row-wrapping handoffs
  have arrows; **F** highlights a component and draws its cross-region, return and
  self connections. **A** toggles every authored connector when a complete dense
  view is preferred. **+** expands cards and clickable relationship labels, while
  **-** restores the overview. Every multi-column row reserves a dedicated
  connector lane, so complete relationship names sit above the cards with visible
  `▶` direction
  markers. Cross-region handoffs include explicit endpoints such as `[4→5]`.
  Component symbols use larger multi-cell badges such
  as `⟦ ⛁ ⟧`, and the right sidebar presents colored circled step numbers inside
  a bordered pipeline panel. Wheel/Page Up/Page Down scroll
  larger diagrams. Node colors match their source citations.
- **Tab / Shift+Tab** follows source annotations across files. Numbered source
  brackets and rounded, color-coded annotation cards use the same citation
  numbers. Arrows connect cards to source; each card has a clickable **COPY**
  button. **V** opens its complete explanation and exact quote.
- Cited source regions keep the collaborator's colored background overlays and
  syntax colors in the tabbed workspace as well as the stacked source viewer.
  Region colors match annotation cards across files (256-color terminals).

Try the included three-file harness:

```sh
pageguide workspace examples/harness/workspace.json --json
```

Ctrl-click any returned URL. Use **[ / ]** or the tabs for files, **T** for the
tree, **G** for the flow diagram, **V** for the full annotation, **E** for its
source, **/** for file search and **Q** to close. The tree becomes a file drawer
in narrow panes. **?** lists workspace controls. Existing single-file citations
keep their original controls.

In the agent, ask:

```text
$pg explain how examples/harness/main.py, runner.py and tools.py process a request, using one code workspace and a linked flow diagram
```

For a small architecture diagram with a clickable database node:

```text
$pg explain examples/architecture/api.py, service.py and db.py as an interactive architecture diagram. Link each node to exact source lines and explain unfamiliar terms.
```

Or create its prepared evidence snapshot directly:

```sh
pg workspace examples/architecture/workspace.json --json
```

Ctrl-click a returned citation to start in diagram view. Click **SQLite task
store** to inspect `db.py`; press **G** to return. This uses the same **$pg**
skill (the terminal command is **pg**), with no new plugin or slash command.

For a larger proof of concept, run:

```sh
./test-diagram-connection.sh
```

The script validates responsive narrow and wide layouts, a 4×4 compact dashboard,
subsystem regions and pipeline sidebar, 16 source-linked components, 21
connections, return and cycle links, click targets and spatial keyboard navigation. It then saves an immutable
workspace and prints one
Ctrl-clickable citation. The example under `examples/diagram-connection/` covers
document ingestion, ETL, storage, filtering, dataset generation, training, model
registration, retrieval, generation, UI output and observability. It performs no
training or network calls; the small Python functions exist to provide exact,
inspectable source anchors for every component.

The workspace manifest lists explicit source files and annotations with checked
quotes. Optional flow steps reference a file and annotation ID; edges describe
calls, returns or other handoffs. Arrows are authored explanations, **not a
recorded execution trace**. All selected source text is embedded in one immutable
local snapshot, so the walkthrough survives source edits or deletion. The tree
includes only selected files, not an automatic scan of the entire repository.
Workspaces support up to 64 files and 40 MiB of source in total. See the
[workspace authoring reference](../skills/pageguide/references/workspaces.md) for
the schema, limits and full controls, and the
[diagram authoring guide](../skills/pageguide/references/diagram.md) for grouping,
component kinds, relationship labels, 4×4 dashboards and validation.

## Slide evidence

For a presentation exported to PDF, `$pg` uses the same evidence pane with the
**full highlighted slide** visible on opening. The slide number appears in the
header and evidence tabs. **C** opens the optional passage crop; **V** returns to
the full slide; **O** compares the original. Explanations and captures from several
slides can share one answer collection. Direct `.pptx` import is not implemented.

Try the included editable [PowerPoint demo](../examples/slides/pageguide-demo.pptx)
and its [PDF export](../examples/slides/pageguide-demo.pdf):

```text
$pg explain examples/slides/pageguide-demo.pdf. Explain the flow on slide 2 and terms on slide 3. Show highlighted evidence from multiple slides in one pane.
```

When creating citations directly, add `--slides` to `pg pdf cite`. Use this
explicit mode for slide exports with one page per slide. PDF papers also open
on their full highlighted pages. See the [PDF reference](../skills/pageguide/references/pdfs.md#slide-decks-exported-to-pdf).

## Web evidence and code evidence use separate viewers

Website citations open a **Web Evidence** workspace with a persistent screenshot
canvas. Summary, captured text, and help open in a panel beside the image, or a
small drawer below it in narrow panes. They never replace the screenshot.
Code and log citations open the source walkthrough with its own reading and
review controls; those shortcuts do not change the web viewer's layout.

The web viewer has clickable toolbar controls. Clicking the screenshot does not
navigate a live website or switch to another view. Unrelated typing is ignored
with a control hint. **Image** is always available to restore the full screenshot
and reset zoom. The viewer replaces its image placement after redraws and keeps
the PNG data available while the viewport is unchanged. Zoom and pan crop the
pixels locally, then upload the resulting viewport as a complete image. This
avoids relying on terminal source-rectangle cropping through a multiplexer.
No additional image library is required. Browser screenshots use the supported
non-interlaced, 8-bit PNG format; unsupported PNG formats keep the fitted image
visible and show a message if zoom is requested.

For faster image loading and zoom, use optional **Pillow>=10**. Without it,
decoding large, filtered PNGs uses the Python fallback and can take several
seconds. Point the installed Herdr link handler and evidence pane at the same
accelerated interpreter:

```sh
python3 -m venv ~/.local/share/pageguide-visual-venv
~/.local/share/pageguide-visual-venv/bin/pip install 'Pillow>=10'
python3 install.py --skill-dir ~/.codex/skills/pageguide \
  --image-python ~/.local/share/pageguide-visual-venv/bin/python --herdr
```

Use your existing skill installation path if different. Upgrades preserve the
selected image interpreter. This does not change your shell's Python or the
`pg` command's interpreter. Native decoding preserves exact pixels and existing
crop checks, and works with older citations. A citation click checks the exact
crop once in the pane before display, rather than again in the link handler.

Initial images use a combined Kitty upload-and-display transaction. The pane
also resends the first image once after 180 ms of idle startup, using a fresh
image ID, so a relay that attaches late can recover without a zoom keypress.
That replay does not clear the text or run continuously. Terminal resize also
resends pixels; ordinary input repaints reuse the uploaded image.

| Web control | Action |
| --- | --- |
| **V Image** | Restore the full image canvas and reset zoom |
| **+ / -** | Zoom the screenshot |
| **Arrows / mouse wheel** | Pan a zoomed image; scroll details when that panel has focus |
| **0 Fit** | Fit the image while keeping the details panel open |
| **D Details** | Show or hide the reading panel |
| **T / S** | Captured text / summary in the panel; image stays visible |
| **O Original** | Compare original and annotated screenshots when available |
| **Tab** | Move focus between the image and details, without switching views |
| **? Help** | Show web controls beside the image |
| **N / P** | Select another citation in this snapshot |
| **Q / Escape** | Close the evidence pane |

The header identifies the saved website and whether the annotated or original
image is showing. If no screenshot was captured, the viewer explicitly says so
and shows the saved text. The browser can be closed after capturing evidence.

This uses the standard Kitty graphics protocol supported by Herdr. Run Herdr
inside an image-capable terminal such as **Ghostty or Kitty**, with
`terminal.kitty_graphics` enabled (Herdr's default). If the image region is blank,
press **t** to inspect text and check your outer terminal's Kitty graphics support.
`PAGEGUIDE_IMAGES=off` disables image output when launching the evidence helper.
No browser or external image viewer is opened as a fallback.

Every new web capture automatically includes its viewport PNG. Existing
text-only citations stay readable; generate a new citation to add an image.
For a saved screenshot and contextual annotations:

~~~sh
pageguide cite ./run/final.txt --annotations ./notes.json \
  --screenshot ./run/final.png --source-url https://example.com/cart --json
~~~

The citation embeds a copy of the PNG, dimensions, and SHA-256, so later edits
or deletion of the original image do not change the evidence. PNGs are limited
to 16 MiB and 32 megapixels. Both text and image remain private local snapshots.
For FIND, the viewport scrolls to the first visible match and points to it with a callout; other
matches can be outside that viewport. For GUIDE, cite the final page proving the
outcome, such as a cart row with the requested item and quantity. The screenshot
records what was visible; it does not by itself certify task completion.

## Arrows and labels in web evidence

FIND captures and GUIDE controls get a bold colored label, an arrow pointing
to the actual webpage element, and a target outline. The style is inspired by
[this callout example](https://github.com/franzenzenhofer/big-arrow-on-the-screen/blob/main/docs/images/real/chrome.png).
The overlay is drawn temporarily in the page during capture; it does not require
an additional desktop application or change the website's saved content.

~~~sh
pageguide web find https://pageguide.github.io/ "Add to Chrome" \
  --callout "Install PageGuide here" --color blue --shape bend -o ./install-evidence
~~~

Colors rotate across steps by default. Choose a named color (red, orange,
yellow, green, teal, blue, purple, pink, black, white) or `#RRGGBB`. Available
looks are `--shape bend|straight|zigzag`, `--style arrow|ring|box`,
`--size S|M|L`, and `--corners round|sharp`. Text and borders automatically use
a contrasting color. GUIDE/session steps use the same options in
`"callout_style":{"color":"green","shape":"straight","style":"box"}`.
These options affect new captures; existing citations keep their saved pixels.

Each annotated citation keeps **both the annotated and original screenshot**.
Press **o** in the evidence pane to compare them. The arrow is an explanation
layer; the original pixels and captured text remain available for verification.
Older citations are unchanged; capture new evidence to get callouts.

For GUIDE, add `"callout":"Add this item"` to a step or let the helper label the
control. An `inspect` or `assert_text` step can specify a locator `target`, for
example a particular cart row with `"callout":"Quantity: 2"`. A targeted text
assertion checks that element. Callouts use observed DOM geometry; they are not
drawn on browser tabs, other windows, or desktop UI. If the target cannot be
labelled without covering it, `annotation_error` explains why a plain screenshot
was kept. The overlay is removed even when screenshot capture fails.

## Visual questions with PixelRAG or image search

Use `$pg` to retrieve images and answer from their pixels, without a scrolling
agent. For example:

```text
$pg what color are the Golden Gate Bridge towers in a photograph? Use PixelRAG and show cropped image evidence.
```

The bundled CLI queries a PixelRAG index and saves images plus local citations:

```sh
pg visual search 'Golden Gate Bridge photograph towers' --top-k 3 -o pageguide-output/bridge
```

Inspect `pageguide-output/bridge/001.png`, then attach an observation and optional
region (x/y/width/height in that PNG's source pixels):

```sh
pg visual cite pageguide-output/bridge/results.json --rank 1 \
  --label 'Tower color' --note 'The towers in this retrieved photo appear orange-red.' \
  --box 551 97 290 182
```

Coordinates depend on the retrieved image; inspect it before choosing a region.
Ctrl-click a citation to open the evidence pane with the selected crop first.
**C** toggles crop/full; **V** restores the full source image, and **Q** closes. Both images stay embedded
after the browser closes or run artifacts are removed. Retrieved candidates are
labelled unreviewed until the agent inspects them and supplies an observation.

The default hosted [PixelRAG API](https://pixelrag.ai/docs) searches Wikipedia
screenshot tiles. It is not an arbitrary live image-search engine. For recent
events or other images, the agent can use available image/web search and import
an explicit candidate manifest with `pg visual import CANDIDATES.json -o NEW_RUN`.
Import preserves search order and does not pretend to apply PixelRAG ranking.
Use `--endpoint URL` with `visual search` for a compatible custom index whose
hits provide original source-page URLs.

PNG retrieval needs no dependencies beyond Python. For JPEG/WebP and other
still images, use a separate environment with optional Pillow>=10:

```sh
python3 -m venv "$HOME/.local/share/pageguide-visual-venv"
"$HOME/.local/share/pageguide-visual-venv/bin/python" -m pip install 'Pillow>=10'
```

Run the helper with that interpreter for imports needing format conversion.
No model download, browser server or account is needed for hosted retrieval.
Queries are sent to the configured index endpoint. See the
[visual workflow reference](../skills/pageguide/references/visual.md) for the
candidate schema, source attribution, limits and agent workflow.

## Website FIND and GUIDE with Playwright

PageGuide can browse rendered websites, search their text, and execute browser
actions while saving evidence. Codex chooses actions from your request; Playwright
runs them. The CLI itself does not contain an LLM or autonomously invent a plan.

For the separate **native WebMCP experiment on Scratch**, see
[the Scratch test and setup instructions](../examples/webmcp/README.md). It probes
site-provided tools first and offers an explicit temporary local adapter demo
with before/after screenshot citations. It uses a newer, separate browser
environment; the adapter is not native Scratch support. To install that isolated
environment, run its offline checks, launch the visible Scratch demonstration,
and print PageGuide evidence links in one step, run:

~~~sh
./test-web-mcp-scratch.sh
~~~

Set `PAGEGUIDE_WEBMCP_HEADLESS=1` for a headless run. The script reuses
`~/.local/share/pageguide-webmcp-venv` and creates a new timestamped output folder.

For the **standard MCP server over stdio** tldraw evidence test, run:

~~~sh
./test-mcp.sh
~~~

A coding agent connects through MCP, creates and verifies a labelled tldraw flow,
and receives the same annotated/original screenshot evidence interface used by
WebMCP. The separate `./test-pageguide-mcp-scratch.sh` exercises Scratch through
standard MCP. See
[`examples/mcp/README.md`](../examples/mcp/README.md) for Pi registration and manual
protocol checks. This standard MCP example does not use browser-native WebMCP.

Install the optional browser dependency in an isolated environment:

~~~sh
python3 -m venv "$HOME/.local/share/pageguide-web-venv"
. "$HOME/.local/share/pageguide-web-venv/bin/activate"
python -m pip install playwright==1.51.0
python -m playwright install chromium
~~~

Linux hosts may also need Playwright's system dependencies (`python -m playwright
install --with-deps chromium`). Run the following commands with that environment
active; the installed `pageguide` launcher uses the active Python interpreter.

**FIND:** open a page and capture literal matches:

~~~sh
pageguide web find https://pageguide.github.io/ "Guide" -o ./web-find-run
~~~

**GUIDE:** ask Codex to inspect the website, choose actions, and verify results:

~~~text
$pageguide find the installation link on https://pageguide.github.io/
$pageguide use Playwright to navigate https://pageguide.github.io/ to its source repository and verify the destination
~~~

Codex can use `pageguide web session -o ./web-session` to keep a browser alive,
inspect each result, and send the next action as a JSON line. It closes the session
with `{"action":"close"}`. A known sequence can also run from a JSON array:

~~~sh
pageguide web guide https://pageguide.github.io/ --steps examples/web-guide.json -o ./web-guide-run
~~~

The sample clicks Method & Examples and checks the destination URL and page text.
Plans stop on the first failure and must finish with a text or URL assertion.
A passing assertion proves only the stated check, not arbitrary task completion.
See [the web skill reference](../skills/pageguide/references/web.md) for session
commands, selectors, adaptive browsing, and evidence handling.

Each run uses a new output folder containing page text, viewport screenshots,
and `trajectory.json` with steps, URLs, timestamps, links/controls, failures, and
local evidence citations. Action targets are outlined before interaction.
Ctrl-click citations in Herdr to inspect the captured **screenshot and text
together** in the evidence pane. Screenshots are embedded in the saved citation
and also available as PNG artifacts. A screenshot failure is reported in the
trajectory and does not become a fabricated image. Previous runs are preserved.

Browser contexts start without your personal cookies or login. Sessions last
only while the process runs. Login, delivery location, CAPTCHA, or site blocking
can prevent a task. The helper does not extract text from PDFs, frames, images,
or canvas; these require additional inspection. No changes to your everyday
browser profile are made. Browser artifacts can contain private page content;
they remain local, and citation URLs cannot be used on a friend's machine.

## Find information in terminal output

~~~sh
pageguide find "error" build.log -C 3
pageguide find "rate limit" examples/terminal.log --json
some-command 2>&1 | pageguide find "warning" -
~~~

Search is literal and case-insensitive by default. --case-sensitive changes
that. Exit status: 0 if found, 1 if no matches, 2 for an input error.
Use Codex for semantic questions such as “which line explains the failure?”;
the command-line search does not call a model.

To retain output from a new command:

~~~sh
pageguide capture -o build.log -- npm run build
pageguide view build.log -o build.html --open
~~~

Capture runs the supplied command directly, merges stdout and stderr, streams
output, and returns the child's exit code. It refuses to overwrite an existing
log. For shell syntax, explicitly invoke your shell, for example:
pageguide capture -o run.log -- sh -c 'printf "hello\n"'.

Capture uses pipes, not a PTY. Interactive apps, full-screen TUIs, shell aliases,
and buffering behavior may differ. It cannot read terminal output from before
capture started. For existing output, save or paste it into a text file.

## Understand jargon

~~~sh
pageguide explain MCP
pageguide explain backoff --source examples/terminal.log
~~~

The CLI uses a bundled glossary, labels definitions as general, and reports
unknown terms rather than inventing a definition. For nuanced, domain-specific,
or contextual meanings, ask $pg in Codex. It can write jargon callouts
next to the exact source phrase.

## Write your own annotations

Annotations are a JSON array (or an object with an annotations array):

~~~json
[
  {
    "start_line": 3,
    "end_line": 4,
    "label": "Why it retried",
    "note": "The service hit a request limit. Backoff means waiting before trying again.",
    "quote": "rate limit",
    "kind": "jargon"
  }
]
~~~

- Line numbers are one-based; end_line is inclusive and defaults to start_line.
- kind is explanation (default), evidence, or jargon.
- quote is optional for compatibility. The Codex skill includes it in new notes.
- Out-of-range lines and quotes absent from the cited range are rejected.
- Quote validation proves a phrase exists, not that the explanation is correct.
- Line references refer to the normalized snapshot: ANSI escapes are stripped,
  CRLF becomes LF, and standalone carriage returns become newlines.
- The HTML embeds a SHA-256 hash of that normalized snapshot, not a live file link.
- Overlapping callouts remain individually selectable.
- Inputs are limited to 10 MiB. Select a smaller excerpt for larger logs.
- Existing reports are preserved unless --force is supplied.

Report files contain the source and notes. The viewer performs no network
requests, but sharing the HTML shares its embedded contents. Source text is
inserted as text, not executable HTML.

## Update or uninstall

Update the clone, then rerun the complete setup:

~~~sh
git pull --ff-only
./setup.sh
~~~

For a Codex-only installation that does not manage shell startup files, rerun
the lower-level installer and include `--herdr` for terminal overlays:

~~~sh
sh install.sh --herdr
~~~

Remove all installer-managed skills, CLI files, shell PATH entries, evidence
snapshots, and PageGuide Herdr state:

~~~sh
./remove.sh
~~~

To test a completely fresh installation in one command:

~~~sh
./remove.sh --reinstall
~~~

Use `--keep-evidence`, `--keep-herdr-state`, or `--keep-shell-path` when needed.
The removal script verifies installer ownership before deleting skill or launcher
paths. It never removes this checkout or arbitrary generated HTML reports and
captured logs.

## Development and tests

~~~sh
python3 -m unittest discover -s tests -p 'test_*.py' -v
sh -n install.sh

# Optional real-browser integration checks:
python3 -m pip install playwright==1.51.0
python3 -m playwright install chromium
python3 tests/browser_check.py
python3 tests/preview_check.py
~~~

GitHub Actions runs the Python suite on Linux (3.9 and 3.13) and macOS (3.13),
plus Chromium checks for search, clickable notes, glossary navigation,
mobile layout, script-injection resistance, and offline behavior.

Layout: skills/pageguide contains the portable skill, helper, and viewer assets;
install.py installs it; examples contains a small annotated terminal session;
tests contains CLI and browser checks.

## Motivation

[PageGuide](https://pageguide.github.io/) makes answers verifiable by locating
their supporting evidence. This project brings that idea to saved terminal
output and assistant explanations: show the exact lines, explain unfamiliar
words beside them, and keep context available.

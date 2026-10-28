# Highlighted paper evidence

Use this workflow for a user-provided PDF or paper URL. Read the paper first and
select the passage that actually supports each claim. Screenshots alone do not
mark the supporting text, and ordinary website FIND cannot extract PDF content.

If PyMuPDF is missing, run `python3 SKILL_DIR/scripts/pageguide.py setup` once. It builds
the environment below, and `pdf` commands then rerun in it automatically.

The optional dependency is PyMuPDF>=1.24. Prefer the isolated interpreter at
`~/.local/share/pageguide-pdf-venv/bin/python` when present. Setup:

```sh
python3 -m venv ~/.local/share/pageguide-pdf-venv
~/.local/share/pageguide-pdf-venv/bin/pip install 'PyMuPDF>=1.24' 'Pillow>=10'
```

Invoke using that interpreter (or another environment with PyMuPDF installed):

```sh
PYTHON SKILL_DIR/scripts/pageguide.py pdf cite /path/to/paper.pdf \
  --page 6 \
  --quote 'A dedicated evidence annotator call then receives the current screenshot' \
  --label 'Screenshot evidence annotator' \
  --note 'Explain what this passage establishes, using plain language.' \
  --source-url https://arxiv.org/pdf/2604.23772 \
  --color yellow -o NEW_OUTPUT_DIRECTORY --json
```

The source can also be an http(s) PDF URL. For a local download, keep the
original URL with `--source-url`; the helper appends the selected page fragment.
Page numbers are **one-based PDF pages**, which may differ from printed numbers.
Use the actual text extracted from that page, not a paraphrase as the quote.
Read the source using available PDF tools; the output's `page.txt` is normalized
text, with original blocks kept separate. The evidence pane includes that text
alongside the page image and explanation.

Matching is case-sensitive. It normalizes whitespace and Unicode ligatures and
joins a line-ending hyphen within the same text block. It does not guess a
semantic match or join unrelated columns. If the quote appears multiple times,
use a more specific passage or explicitly choose `--occurrence N`; inspect the
returned coordinates and screenshot. A missing quote fails without fabricating
a highlight. Scanned pages need OCR, which this command does not perform. Chart
and figure regions are visual evidence; do not pretend they were text matches.

Each citation packages one checked passage:

- Native PDF highlight annotations locate matched words in their source lines.
  Long passages stay split into line rectangles instead of painting a column.
- A full highlighted page, original rendered page and focused highlighted crop
  are embedded in the immutable snapshot. The original PDF is not modified.
- `highlighted-page.pdf` is a separate **one-page** PDF with a native highlight
  and the explanatory annotation, which the user can also open in a PDF reader.
- The helper records source PDF hash, page, normalized quote, explicit occurrence
  and highlight coordinates in unrotated PDF points. The note is agent-authored,
  not text written by the paper's authors. Matching proves location, not the
  correctness of the agent's interpretation.

Inspect `passage.png` before returning the citation. Tell the user to
**Ctrl-click**: new PDF citations start on the full highlighted page. **O** compares with the
original full page, **V** restores the full highlighted page, **C** toggles the
highlighted crop, **D/T** show explanation/extracted text, and **Q** closes.
Do not open the pane automatically. Existing citations remain immutable;
return newly generated URLs to replace earlier unmarked evidence.

## Reading the PDF in the terminal

New citations save the original PDF once in the local evidence store, keyed by
its SHA-256. They open the cited page with highlights and keep the answer beside
it when used in a collection. To enable page browsing, use an interpreter with
PyMuPDF for the Herdr pane as well as for citation creation:

```sh
python3 install.py --skill-dir ~/.agents/skills/pageguide \
  --image-python ~/.local/share/pageguide-pdf-venv/bin/python --herdr
```

Use your existing skill path if different. Pillow accelerates images; PyMuPDF
renders document pages. The pane initially uses the already saved citation
image; it opens the original document only when you browse another page.

- **Page Up/Down** with image focus, **{ / }**, or the clickable **Prev page /
  Next page** controls browses the actual saved PDF, including uncited pages.
- **E Cited page** returns to the selected evidence's original page and highlight.
- **N/P** selects another evidence item, keeping each item's PDF reading position.
- **C** returns to the cited passage crop. **V** fits the current full page.
- **O** compares the original page with the page containing citation highlights.
- **T Text** always shows the cited source text, not text from an uncited page
  currently being browsed. The page indicator shows when these differ.

Only requested pages are rendered, with at most two rendered page groups cached.
In collections, highlights from citations for the same PDF are applied to their
pages when browsing. Browsing an uncited page does not create a new citation.
The original PDF is never modified, its hash is checked before opening, and
navigation does not follow PDF links, execute scripts or fetch URLs.

The document is stored separately from the embedded evidence images so several
citations share one copy. Deleting the input PDF does not break browsing.
If the saved document is removed or damaged, browsing reports an error and the
embedded citation remains readable. Older citations without the saved-document
metadata retain their original view; regenerate them to enable PDF browsing.

When an answer cites several passages, group the checked captures and the
explanation using [collections.md](collections.md). Return its collection URLs
so all passages, highlights and the answer are navigable in the same pane.

Colors: yellow, blue, green, orange, pink, purple. Default resolution is 120 DPI;
`--dpi` accepts 72–180. Limits: 64 MiB input PDF, 32 megapixels and 16 MiB per
rendered PNG, plus the existing 80 MiB snapshot limit. Use a new output directory
for each passage; earlier artifacts are never overwritten. No browser, server,
image-generation model or PixelRAG index is needed for a supplied PDF.

## Skim on macOS

Skim can show the evidence as native PDF highlights with its normal text
rendering and zoom. Use it when requested instead of relying on the terminal
image for reading. On a Mac with Skim installed, **X Skim** in the PDF evidence
pane creates a full PDF copy and opens the selected citation's page. Repeated
opens in the same pane reuse the copy and change the selected page.

To export or open from the command line:

```sh
PYTHON SKILL_DIR/scripts/pageguide.py pdf skim 'CITATION_URL' \
  -o NEW_OUTPUT_DIRECTORY --open --json
```

Replace `CITATION_URL` with an actual generated PDF or collection citation.
Use the interpreter with PyMuPDF; it must also be the pane's `--image-python`
for **X Skim**. The export contains:

- `pageguide-highlighted.pdf`: the full document with selectable text, native
  highlight annotations, explanation notes and evidence bookmarks. Page numbers
  are preserved. All citations in the selected collection for the same PDF are
  included; webpages and other PDF documents are excluded.
- `evidence.json`: numbered explanations, quotes, pages and the original PDF hash.
- `open-in-skim.applescript` and `README.txt`: a page-jump launcher and instructions.

The helper checks the saved PDF hash and matches every quote against its actual
text again before adding highlights. It does not modify the input PDF or existing
citations, and requires a new output directory. Exported highlights are standard
PDF annotations, not a rendered page image or Skim-specific extended attributes.

`--open` calls macOS `osascript` with the PDF path and page as separate arguments.
Skim must be installed; macOS may ask to allow Automation on first use. The app
opens only after an explicit command or **X Skim** action. On Linux, omit `--open`
to create the same highlighted PDF for transfer; the server cannot open a local
Mac app. If the saved original PDF is missing, regenerate its citations first.

Skim's [AppleScript documentation](https://sourceforge.net/p/skim-app/wiki/AppleScript/)
describes its automation. Opening and navigation need a live Mac test; Linux
tests verify the exported PDF and the command arguments only.

## Slide decks exported to PDF

Add `--slides` when the source is a slide deck exported with one PDF page per
slide. For example, from the repository root:

```sh
PYTHON SKILL_DIR/scripts/pageguide.py pdf cite examples/slides/pageguide-demo.pdf \
  --slides --page 2 --quote 'CAPTURE' --label 'Slide 2: Capture evidence' \
  --note 'Save a supporting quote, slide image and annotation before review.' \
  --color blue -o NEW_OUTPUT_DIRECTORY --json
```

The citation starts with the **entire highlighted slide fitted to the canvas**,
including its figures and surrounding text. The source remains a rendered PDF
page; the pane does not embed PowerPoint or make its shapes editable. The header
shows the slide number; collections label these captures as slides and retain
the full-slide default for each item. **C** switches to the optional passage
crop; **V** restores the full highlighted slide; **O** compares the original.
Group citations from several slides with the existing collection command.

To let a click open the original deck, add `--pptx DECK.pptx` (needs `--slides`). With
`~/.config/pageguide/open-pdf-in` set to `powerpoint` on macOS, a click makes a marked
copy of the deck (a red outline over the cited words, scaled from the PDF word boxes),
opens it in PowerPoint and jumps to the slide. `pageguide.py pdf pptx CITATION -o
NEW.pptx [--open]` does the same by hand. The original deck is never modified; the deck
must match the PDF's page count and be unchanged since citing. Without `--pptx`, or with
another viewer setting, slide citations open in the pane as before.

Web captures keep their existing initial views. Slides mode is
explicit; wide paper pages are not automatically classified as presentations.
Existing citations are immutable: generate new slide citations with `--slides`
instead of rewriting earlier crop citations. Direct `.pptx` import is not
implemented.

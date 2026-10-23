# Highlighted paper evidence

Use this workflow for a user-provided PDF or paper URL. Read the paper first and
select the passage that actually supports each claim. Screenshots alone do not
mark the supporting text, and ordinary website FIND cannot extract PDF content.

The optional dependency is PyMuPDF>=1.24. Prefer the isolated interpreter at
`~/.local/share/pageguide-pdf-venv/bin/python` when present. Setup:

```sh
python3 -m venv ~/.local/share/pageguide-pdf-venv
~/.local/share/pageguide-pdf-venv/bin/pip install 'PyMuPDF>=1.24'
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
**Ctrl-click**: the pane starts on the highlighted crop. **O** compares with the
original full page, **V** restores the full highlighted page, **C** toggles the
highlighted crop, **D/T** show explanation/extracted text, and **Q** closes.
Do not open the pane automatically. Existing citations remain immutable;
return newly generated URLs to replace earlier unmarked evidence.

When an answer cites several passages, group the checked captures and the
explanation using [collections.md](collections.md). Return its collection URLs
so all passages, highlights and the answer are navigable in the same pane.

Colors: yellow, blue, green, orange, pink, purple. Default resolution is 120 DPI;
`--dpi` accepts 72–180. Limits: 64 MiB input PDF, 32 megapixels and 16 MiB per
rendered PNG, plus the existing 80 MiB snapshot limit. Use a new output directory
for each passage; earlier artifacts are never overwritten. No browser, server,
image-generation model or PixelRAG index is needed for a supplied PDF.

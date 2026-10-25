# One answer with several evidence items

Use an **evidence collection** when a single answer relies on multiple PDF
passages, webpages, saved screenshot observations, or a mixture of these.
Capture and verify the sources with their existing workflows first. Then group
those citations with the answer; do not ask the user to open separate panes to
follow each source.

Write a task-local manifest:

```json
{
  "version": 1,
  "title": "How the system works and where to install it",
  "answer": [
    {"text": "Explain the model behavior supported by this passage.",
     "evidence": ["method"]},
    {"text": "Explain the installation option visible on the project website.",
     "evidence": ["install"]},
    {"text": "Explain a relationship supported by both sources.",
     "evidence": ["method", "install"]}
  ],
  "items": [
    {"id": "method", "label": "Method passage", "citation": "RETURNED_PDF_CITATION_URL"},
    {"id": "install", "label": "Installation link", "citation": "RETURNED_WEB_CITATION_URL"}
  ]
}
```

Replace the citation values with actual local URLs returned by `pdf cite`, web
capture, `visual cite` or `cite`. Preserve them exactly. Each item ID must be
unique; every answer claim must reference one or more item IDs. Reuse an ID
when several claims share evidence. The same saved source annotation must not
be listed twice. Labels are optional and default to the source annotation.

```sh
python3 SKILL_DIR/scripts/pageguide.py collection MANIFEST.json --json
```

The returned URLs share a new snapshot identifier. **Use these collection URLs
in the final response**, with the same numbered references in the answer. The
original per-capture URLs remain independent snapshots. Clicking a collection
citation selects that evidence and opens the whole answer's collection.

The manifest does not fetch websites or run a model. Its answer is agent-authored
explanation, not source text. Exact source quote checks establish where evidence
occurs, not that a claim is logically supported. Inspect that relationship yourself.

## Pane behavior

- The source image stays visible. Tabs select captures. Wide panes also show an
  evidence list on the left; narrower panes use **L Evidence** instead.
- **A Answer** shows the whole explanation. Its clickable source numbers select
  the supporting item, including claims backed by several captures. The claim
  linked to the selected item is marked, and initially scrolled into view.
- **S Note** shows the selected source's rounded annotation card, explanation,
  exact quote and clickable COPY control. Narrow drawers show readable text.
- **T Text** reads the selected captured/extracted source and starts near its
  cited lines. The image remains visible.
- **N/P** or **[ / ]** moves between evidence across PDF pages and websites.
  Every item retains its zoom, crop/original choice and reading position.
- For new PDF captures, **Page Up/Down** with image focus or **{ / }** browses
  the saved PDF document; **E** returns to the selected citation's page.
  This is separate from switching evidence with **N/P**. Citation highlights
  for the same document are drawn on their pages during browsing.
- **C/O/V** keeps the existing crop, original comparison and full-image controls.
  **V** also keeps the collection's explanation panel open; **D** toggles it.
- **R/F** marks the current item reviewed/flagged for this open pane.
  **Y** or COPY copies that item's globally numbered explanation and source.
- **Tab** switches keyboard focus between image and details. Arrows scroll the
  focused explanation or pan a zoomed image. **Q/Escape** closes.

Do not automatically open a pane while answering; return citations for Ctrl-click.

## Snapshot and performance

The collection embeds its selected captures, including original and annotated
images, crops, URLs, source text and annotations. It survives deletion of the
original capture files and snapshots. Shared captures are embedded once even
when several of their annotations are referenced. Each source's capture time
is retained.
Full PDF browsing additionally uses the hash-verified document saved once in
the local PDF store. If that document is missing, the embedded page evidence
still works; browsing other PDF pages requires regenerating its citations.

Source hashes, references, ranges and quotes are checked on load. Image/crop
integrity is checked before a source is displayed; other sources validate on
selection. Only two source image groups are retained in the terminal cache;
view state is retained for every item. This avoids decoding/uploading all images
when opening a large collection. Existing standalone captures and code workspaces
keep their behavior and citation formats.

Limits: 64 evidence items, 128 answer claims, 64,000 answer characters, 1 MiB
authoring manifest and the existing 80 MiB snapshot cap. References must be saved
local PageGuide citations. Nested collections and code-workspace snapshots are
rejected; code/process explanations should use the existing code workspace.

## Color-code each evidence item

When a collection has several PDF citations, give each a different
`--color` (yellow, blue, green, orange, pink, purple) when running `pdf cite`.
The color is kept in the pane and in the Skim export, so each highlight stays
distinguishable. In the final answer, put the matching colored square before
each citation number (yellow 🟨, blue 🟦, green 🟩, orange 🟧, purple 🟪, pink
🩷), for example `🟨 [1](URL)`. The terminal cannot color the link itself, so
the emoji is the color key. Six colors exist; with more items, reuse a color
only for evidence that belongs to the same claim, and say so.

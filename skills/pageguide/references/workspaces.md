# Repository explanations across files

Use a **code workspace** when an explanation follows a process across two or
more files. One citation opens all selected files in the same terminal evidence
pane. File tabs, a directory tree and a source-linked flow diagram stay inside
that pane. Web screenshots keep their separate web evidence viewer.

1. Read the relevant files with `pageguide.py guide FILE` to establish exact
   line numbers. Select files that explain the user's question. Do not collect
   an entire repository, private configuration or unrelated files by default.
2. Write a JSON manifest like `examples/harness/workspace.json` in the repo.
   Each annotation needs a stable `id`, inclusive `start_line` / `end_line`,
   `label`, plain-language `note`, and exact nonempty `quote`.
3. Add optional `flow` steps that reference a file path and annotation ID. Add
   labeled `edges` between step IDs to describe the observed handoffs, calls,
   returns or branches. Include uncertainty in the note when a relationship is
   inferred. These are authored explanations, not captured runtime traces or an
   automatically proven call graph. Do not invent a connection just to complete
   a diagram.
4. Save the workspace and use its returned citation URLs:

   ```sh
   python3 SKILL_DIR/scripts/pageguide.py workspace MANIFEST.json --json
   ```

The manifest has `version: 1`, a `title`, a `root` directory, `files`, and optional
`flow` / `edges`. Root is relative to the manifest's directory (or absolute).
File paths are relative to root. Annotations are inline in each file entry;
`flow[].file` must match one of those paths and `flow[].annotation` must match an
annotation ID in that file. Each step has an `id` and `label`, and may include a
concise `short_label` plus a plain-text `group` used by the compact dashboard
sidebar. Each edge has `from`, `to`, and a one-word or two-word `label`. Legacy
`style` values are accepted but have no semantic meaning; the staged view uses a
single consistent dashed relationship treatment. No source is fetched or executed to
validate a flow.

A file entry may also set `source_url` to the GitHub blob URL for that file
(without a line fragment). Diagram cards, `↗` links and annotation notes then
use `<source_url>#Lx-Ly`, while the workspace source pane reads the embedded
snapshot. Fetch the mirror with
`python3 SKILL_DIR/scripts/pageguide.py github fetch URL --explain -o TASK_DIR`, then copy
the `source_url` values from `TASK_DIR/github.json` into the manifest. A blob
URL mirrors one file; a repository or tree URL mirrors matching text files.

For an architecture/diagram request, add `"view": "diagram"` to enable the
staged truecolor viewer from the normal evidence workspace with **G**. This is
optional; existing manifests retain the classic diagram. Nodes reuse the
`flow` array and may set `kind` to `process` (default), `service`, `database`,
`tool`, `input` or `output`. A database node is a source-linked component, not a live
database browser. Link it to the actual implementation, such as `db.py`'s
query function. Start with one verified annotation per node; use separate nodes
for separate responsibilities. The viewer lays out cards and routes arrows;
do not write drawing coordinates or embed another UI in the manifest.

The diagram follows authored node order. It consumes the complete live terminal
width, spreads component columns across available horizontal space, and wraps
additional components into rows; compact graphs with
12 or more nodes use four columns. Consecutive nodes sharing a `group` are shown
inside labeled subsystem rectangles. Short connectors show nearby and
row-wrapping forward handoffs. Returns, cycles and dense branches use sharp `↩`,
`↻` or `→` target badges inside their source card; **F** draws those cross-region
connections for the selected component without showing every long rail at once.
**A** toggles all authored connectors for a complete dense view.
The compact overview shows numbered relationship badges; **+** expands them into
individually clickable labels. Every multi-column row reserves a relationship
lane above component cards, allowing complete labels and explicit `▶` direction
markers even when the manifest has no groups.
Cross-region handoffs carry endpoint text such as `[4]→[5]`. In the truecolor
viewer, groups also form a numbered, connected stage strip. Components use the
same citation colors as the evidence pane and relationship text occupies a lane
between adjacent cards. Cross-stage edges leave their actual source cards, travel
through reserved left/right corridors selected by proximity and enter their actual
targets. Every visible component reference uses the global evidence citation
number and color; the ledger identifies endpoints such as `[4]→[5]` and preserves
every label as a compact summary. The legend explains colors, kinds
and route notation. Every node has one output stem; multiple outgoing
relationships branch only after sharing that stem. Different-colored routes
enter separate target ports and use non-joining overpasses wherever they cross.
Every visible route carries its one-word or two-word description directly on a
horizontal segment, including wrapped and side-corridor relationships.
Clicking a stage isolates its components;
clicking a component zooms to its source evidence and direct relationships;
clicking a connector or relationship label keeps the full map in place while
highlighting that exact edge and its two endpoints; unrelated content is dimmed.
Component headers use larger multi-cell badges such
as `⟦ ⛁ ⟧`; this is more predictable in terminal layouts than a double-width
emoji such as `🗃`. The bordered sidebar uses circled step numbers and matching
citation colors for direct pipeline navigation. Labels may be shortened
on the diagram; opening the node gives its exact
source and full annotation. Try `examples/architecture/workspace.json` for an
API, service and SQLite example.

The following shows the shape; author actual ranges and quotes from the files:

```json
{
  "version": 1,
  "title": "Follow task creation",
  "root": "/path/to/repository",
  "files": [
    {"path": "app.py",
     "source_url": "https://github.com/owner/repo/blob/<commit>/app.py",
     "annotations": [
      {"id": "request", "start_line": 7, "end_line": 8,
       "label": "Request two tasks", "note": "Pass the same list to add_task twice.",
       "quote": "add_task(tasks, \"Install PageGuide\")"}
    ]},
    {"path": "tasks.py", "annotations": [
      {"id": "create", "start_line": 4, "end_line": 8,
       "label": "Create a task", "note": "Validate the title and append an unfinished task.",
       "quote": "tasks.append({\"title\": title.strip(), \"done\": False})"}
    ]}
  ],
  "flow": [
    {"id": "start", "label": "Request tasks", "file": "app.py", "annotation": "request"},
    {"id": "add", "label": "Create task", "file": "tasks.py", "annotation": "create"}
  ],
  "edges": [{"from": "start", "to": "add", "label": "calls add_task"}]
}
```

The helper checks every quote, range, file hash and graph reference. The saved
snapshot embeds the selected source text, so deleting or editing the original
files later does not change the evidence. The file tree contains only explicitly
included files, with annotated files highlighted and context files dimmed.
Context files may use an empty annotation array; at least one annotation must
exist across the workspace. Limits: 64 files, 10 MiB per file, 40 MiB source
total, 256 flow steps and 1,024 edges; the serialized snapshot must also fit the
existing 80 MiB limit. Paths escaping root, including symlinks, are rejected.

Tell the user to **Ctrl-click** any workspace citation. Do not open the pane
automatically. In the pane:

- Click file tabs, or use **[ / ]**, to switch files. Scroll and search are
  remembered per file.
- **T** focuses/toggles the file tree. Arrow keys select entries; Enter opens a
  file. Narrow panes show a file drawer instead of squeezing the code.
- **Tab / Shift+Tab** (or **N/P**) selects annotations across all included files.
- Wide panes show the same rounded, numbered, color-coded annotation cards as
  single-file evidence, with arrows to the cited lines. Click a card to select
  and highlight it (or its **COPY** button to copy the explanation and exact
  source); **0** clears the highlight without moving the selection. Long notes
  show **V full note**; **V** opens their complete text and quote.
- Cited code regions have the same background overlays as the stacked source
  viewer, while retaining syntax colors. Their colors match the numbered cards
  across files. Overlays require a 256-color terminal; basic terminals retain
  colored brackets and readable source.
- For a workspace authored with `view: "diagram"`, **G** opens the staged
  truecolor diagram as a full-canvas dashboard; **G** there returns to source.
  Directional arrows
  select the nearest node in that visual direction; Enter or clicking its card
  opens the exact file, highlighted range and annotation. Large graphs start in
  a compact overview with a grouped pipeline sidebar. **+** expands component
  cards and their individually clickable relationship labels; **-** restores the
  overview. **F** dims unrelated cards and draws the selected component's direct
  cross-region, incoming, outgoing and self connections. **A** toggles all
  authored connectors. **G** returns to the diagram. Every visible component
  reference—card badge, in-card chip, relationship label, and handoff
  ledger—uses the same global citation number and evidence color as the source
  pane. **L** switches between cards and the text
  outline. Wheel/Page Up/Page Down scroll a large diagram; resizing changes the
  responsive column count without changing source anchors. The truecolor viewer
  uses click-to-zoom semantic levels (map → stage → component); Escape backs up,
  **0** restores the map, Enter opens focused source, and **C** hands off to this
  normal workspace. Clicking a component card (or its **↗** link) opens the same
  citation number and color in the source pane with its card and cited lines
  highlighted; press **0** there to clear that highlight. **Ctrl+Enter** is an
  alternate diagram opener when the terminal supports modified Enter reporting.
- **V** reads the complete annotation and quote; **E** returns to cited source.
- Arrows/Page Up/Page Down scroll; **/** searches the current file; **F3** goes
  to the next matching line. **R/F** review/flag, **Y** copies, **?** shows help,
  and **Q/Escape** closes.

Legacy single-file and website citations keep their existing controls and
formats. Existing independent single-file citations cannot be combined merely
by clicking them; generate a workspace for a shared multi-file explanation.

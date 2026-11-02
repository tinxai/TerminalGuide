# Authoring source-linked terminal architecture diagrams

Visual planning reference: [`assets/planner-flow-reference.png`](assets/planner-flow-reference.png).
Use its wide swimlane composition, restrained card copy, shared output stems,
and direct endpoint routing as design guidance—not as
source evidence or a layout to copy literally.

Read this reference whenever the user asks for an architecture, component,
pipeline, dependency or flow diagram. The diagram is a PageGuide code workspace,
not an image, Mermaid document or inferred runtime trace. Every component opens
verified source from the immutable workspace snapshot.

## Required workflow

1. Identify the smallest set of source files that proves the requested
   architecture. Do not scan or include secrets, generated trees or unrelated
   configuration.
2. Run `python3 SKILL_DIR/scripts/pageguide.py guide FILE` for each selected file
   to establish one-based line numbers.
3. Give every meaningful component one annotation with an exact range, a stable
   `id`, a concise label, a plain-language note and an exact nonempty quote from
   that range.
4. Add a `flow` node for each component. Its `file` and `annotation` must point to
   that verified annotation.
5. Add every evidence-supported relationship to `edges`. Use a short verb phrase
   such as `writes records`, `loads model` or `returns response`.
   Do not put arrow characters or endpoint numbers in the label; the renderer
   adds those. Do not invent a relationship to make the drawing look complete.
6. Set `view` to `diagram`, save the manifest and run:

   ```sh
   python3 SKILL_DIR/scripts/pageguide.py workspace MANIFEST.json --json
   ```

7. Return one of the generated citations and tell the user to Ctrl-click it.

## Manifest fields used by the renderer

```json
{
  "version": 1,
  "title": "Document pipeline",
  "view": "diagram",
  "root": ".",
  "files": [
    {"path": "pipeline.py", "annotations": [
      {"id": "collect", "start_line": 4, "end_line": 6,
       "label": "Collect documents", "quote": "collect(source)",
       "note": "Read records from the configured source."}
    ]}
  ],
  "flow": [
    {"id": "collector", "label": "Document collector", "short_label": "Collector",
     "kind": "input", "group": "Ingestion", "file": "pipeline.py", "annotation": "collect"}
  ],
  "edges": [
    {"from": "collector", "to": "raw_store", "label": "writes records"}
  ]
}
```

Required flow fields are `id`, `label`, `file` and `annotation`. Use optional
`short_label` for the compact card name while retaining `label` as the complete
semantic name. Prefer one or two words on the card. Optional `kind` controls the
terminal badge and card treatment:

| kind | rendered badge | use for |
|---|---|---|
| `input` | `⟦ ▶ ⟧` | request, source or entry boundary |
| `service` | `⟦ ⚙ ⟧` | application service or orchestrator |
| `database` | `⟦ ⛁ ⟧` | persistent store, registry or index |
| `tool` | `⟦ ◆ ⟧` | retriever, external tool or utility |
| `process` | `⟦ ◇ ⟧` | transform, filter or pipeline stage |
| `output` | `⟦ ■ ⟧` | response or terminal result |

`⛁` is intentionally used instead of `🗃`: emoji often occupies two terminal
cells and breaks borders. Legacy edge `style` values are accepted but carry no
meaning; do not encode primary, return, asynchronous or exception semantics in
line style. The staged renderer uses one consistent dashed relationship style.
Different-colored routes never fuse: converging edges use separate target ports,
and crossings use a horizontal overpass with a one-cell gap in the vertical line.
Do not add drawing coordinates. Layout, colors, icons, terminal-width expansion,
arrow-pane fallback and hit targets are renderer responsibilities.

## Grouping and 4×4 dashboards

`group` is a semantic subsystem name, not a color or coordinate. Consecutive
nodes with the same group are enclosed in one labeled rectangle. Keep each group
contiguous in the `flow` array.

For a 16-component proof of concept, use four consecutive groups of four nodes:

```text
nodes  1–4   Ingestion and storage
nodes  5–8   Training and indexing
nodes  9–12  Online RAG
nodes 13–16  Generation and operations
```

On a sufficiently wide pane, compact graphs with at least 12 nodes use four
columns. A 16-node manifest therefore produces a 4×4 dashboard. Smaller panes
fall back responsively rather than clipping cards. Do not add empty or duplicate
nodes merely to reach 16.

Authored order matters. Put the main causal path in order so consecutive edges
form the clean overview. For example, order `collector`, `raw_store`, `etl`,
`processed_store`, then author the corresponding edges in that direction.
Cross-region, return, branch and self edges are still retained.

## Relationship rendering

Every edge must have a meaningful one-word or two-word label, such as `writes
records`, `loads model`, or `returns response`. The renderer defensively displays
at most the first two words so connection lanes remain scannable. Every rendered
route—including row wraps and side-corridor routes—must keep that description
attached to the route. For adjacent cards, place the caption immediately above
the horizontal line so the route visually underlines its text. Never leave a
visible relationship unlabeled or put its caption on a detached canvas row.
The renderer provides three redundant representations:

- a complete labeled connector in a dedicated lane above consecutive cards, with a visible `▶` (this applies to grouped and ungrouped multi-column diagrams);
- a clickable relationship row inside the source card;
- an explicit cross-region route such as `[4→5] feeds quality`.

The default overview draws consecutive and row-wrapping handoffs. **F** traces
all direct relationships of the selected component, including returns, branches
and self-edges. **A** toggles every authored connector. This avoids unreadable
spaghetti by default without dropping graph relationships.

A cross-region transition should be authored normally:

```json
{"from": "processed", "to": "quality", "label": "feeds quality"}
```

When those are consecutive nodes at a group boundary, the renderer produces a
labeled bus from the first region and a downward arrow into the first card of the
next region. Never encode `[4→5]` yourself; numbering is generated from flow
order.

## Interaction supplied automatically

The normal evidence workspace remains the entry point. Press **G** to open the
truecolor viewer. It consumes the full live terminal width and redistributes
columns whenever the terminal is resized. `group` values become numbered stages connected in an
always-visible stage strip and bounded stage lanes. Every component uses the same
citation color as the evidence pane while its icon preserves semantic kind.
Adjacent connectors reserve a label lane so the
relationship verb appears between the parts. Every cross-stage edge is also
routed from its actual source card to its target card through the nearest of the
reserved left/right corridors; the handoff ledger remains a textual summary rather than a substitute
for the connection. Cards, in-card chips, route labels and the ledger all use the
global evidence citation number and color, with exact endpoint pairs such as
`[15]→[14]`; stage-local addresses remain internal layout metadata. The legend
explains component/stage colors, kinds, handoffs,
returns and self-links. Every connector uses the same regular dashed line and
hollow arrowhead; line style has no semantic meaning. All outgoing relationships
from one card share a single bottom stem before branching. Click a stage to isolate it, click a
component to zoom into its evidence, or click any visible connector/relationship
label to highlight that route and both endpoint cards in place. The full map
remains stable and unrelated nodes/routes are dimmed rather than replaced by a
new panel. Selecting a relationship also preserves the current vertical scroll
position instead of jumping back to the top. The Source Evidence heading and
**↗** affordance open its exact cited source. Arrow keys, Page Up/Down and the
mouse wheel scroll the canvas. Escape moves back one level, **0** restores the
system map, and **G** returns to the normal workspace. Enter on a focused
component also opens its source. **Ctrl+Enter** is an alternate
opener when the terminal reports modified Enter keys. This
is semantic zoom: it preserves authored graph and source IDs rather than scaling
terminal text.

The classic workspace remains available with **C** and provides:

- Arrow keys: select the nearest component spatially.
- Enter or card click: open exact source lines.
- Click a relationship row: open its target component.
- `G`: open the staged diagram from the normal workspace; return to the normal workspace from the staged map.
- `+` / `-`: expanded cards / compact dashboard.
- `F`: trace selected component relationships.
- `A`: show or hide all authored connectors.
- `L`: switch to the text outline.
- Wheel or Page Up/Page Down: scroll a large canvas.
- Pipeline sidebar entries are numbered, colored and clickable.
- `Q`: close (Escape backs out of truecolor focus before closing).

## Quality checklist

Before returning a citation, verify:

- every node resolves to an existing file annotation;
- every quote exists inside its declared line range;
- every edge endpoint exists and its label describes an evidenced relationship;
- card names use concise `short_label` values when full labels are long;
- every relationship label contains no more than two words;
- every visible route has its description attached directly to that route;
- no meaning is assigned to solid versus dashed line styles;
- multiple outgoing relationships share one source stem before branching;
- different-colored routes use separate target ports and never merge at crossings;
- the main path follows authored node order;
- group members are contiguous and group names describe subsystems;
- database/index/registry nodes use `kind: "database"`;
- relationship labels are concise but specific, not generic words like `uses`;
- return, branch and self relationships are included when supported;
- no coordinate, terminal escape sequence, secret or unrelated file is present;
- `pageguide.py workspace ... --json` succeeds before citing the result.

Inside the PageGuide repository, `./tests/test-diagram-connection.sh` additionally
validates the 16-component demonstration, 4×4 dashboard, grouping, source hit
targets, relationship labels, trace/all-edge modes and responsive layouts.

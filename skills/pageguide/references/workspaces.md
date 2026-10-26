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
annotation ID in that file. Each step has an `id` and `label`; each edge has
`from`, `to`, and `label`. No source is fetched or executed to validate a flow.

For an architecture/diagram request, also follow [diagram.md](diagram.md) and add
`"view": "diagram"` to open the saved workspace on its interactive diagram
instead of source. This is optional; existing manifests and citations still open
on code. Nodes reuse the `flow` array, may set a contiguous semantic `group`, and
may set `kind` to `process` (default), `service`, `database`, `tool`, `input` or
`output`. A database node is a source-linked component, not a live
database browser. Link it to the actual implementation, such as `db.py`'s
query function. Start with one verified annotation per node; use separate nodes
for separate responsibilities. The viewer lays out cards and routes arrows;
do not write drawing coordinates or embed another UI in the manifest.

The diagram follows authored node order. On wide panes it uses multiple columns:
the primary path reads left-to-right, then continues on the next row in the
opposite direction so adjacent steps remain close. Narrow panes responsively
reduce the column count down to one. To get a useful horizontal architecture,
list the main path first in `flow`, keep labels concise, put a branch directly
after the node that introduces it when practical, and use explicit labeled
`edges` for every handoff, branch, cycle or return. Do not provide coordinates;
the viewer owns responsive layout. Every card retains a numbered outgoing link,
so navigation remains usable even when a connector must cross or wrap. Labels
may be shortened on the diagram; opening the node gives its exact source and full
annotation. Try `examples/architecture/workspace.json` for a small API example
or `examples/diagram-connection/workspace.json` for a grouped 16-component,
21-relationship dashboard with labeled arrows, returns, branches and a self-loop.

The following shows the shape; author actual ranges and quotes from the files:

```json
{
  "version": 1,
  "title": "Follow task creation",
  "root": "/path/to/repository",
  "files": [
    {"path": "app.py", "annotations": [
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
  it or its **COPY** button to copy the explanation and exact source. Long notes
  show **V full note**; **V** opens their complete text and quote.
- Cited code regions have the same background overlays as the stacked source
  viewer, while retaining syntax colors. Their colors match the numbered cards
  across files. Overlays require a 256-color terminal; basic terminals retain
  colored brackets and readable source.
- **G** opens the authored diagram. Arrows select a node; Enter or clicking its
  card opens the exact file, highlighted range and annotation. **G** returns to
  the diagram. Click a labeled outgoing link to open its target. Node colors
  match source citation colors. **L** switches between cards and the text
  outline. Wheel/Page Up/Page Down scroll a large diagram; resizing relayouts
  it without changing source anchors.
- **V** reads the complete annotation and quote; **E** returns to cited source.
- Arrows/Page Up/Page Down scroll; **/** searches the current file; **F3** goes
  to the next matching line. **R/F** review/flag, **Y** copies, **?** shows help,
  and **Q/Escape** closes.

Legacy single-file and website citations keep their existing controls and
formats. Existing independent single-file citations cannot be combined merely
by clicking them; generate a workspace for a shared multi-file explanation.

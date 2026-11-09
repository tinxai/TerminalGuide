# PR #85 — workspace, diagram, and PDF evidence

Source commit: `d811e1b0549e58c24b0c674258ac0ae16a21ebe1`.

Static code/diagram exports, not interactive terminal screenshots or app runtime proof.
The PDF examples are explicitly generated fixtures, not changed repository PDFs.

[Captured test output: 94 passing tests](tests.log)

## Architecture

![Source-backed architecture](change-003-visual-0.png)

Sources match the reviewed head. This is a scoped authored architecture, not a complete call graph.
Structural checker: 0 errors, 5 possible missing-edge warnings from module-wide references.
No database changes are demonstrated: Snapshot files are local file storage.

## PDF-arrow renderer fixture

| Before fixture | After fixture |
| --- | --- |
| ![Before fixture](change-005-visual-1.png) | ![After fixture](change-005-visual-2.png) |


## docs/pr-evidence.md

Document how to generate code workspaces, author architecture/database diagrams, and attach quote-checked PDF evidence without claiming that screenshots prove runtime behavior.

[Full diff](change-001.diff)

![change-001-1.png](change-001-1.png)

![change-001-2.png](change-001-2.png)

![change-001-3.png](change-001-3.png)

![change-001-4.png](change-001-4.png)

![change-001-5.png](change-001-5.png)

![change-001-6.png](change-001-6.png)

![change-001-7.png](change-001-7.png)

![change-001-8.png](change-001-8.png)

![change-001-9.png](change-001-9.png)

## skills/pageguide/scripts/pageguide.py

Route the new pr subcommand to the local PR evidence builder. Existing diff commands keep their current behavior.

[Full diff](change-002.diff)

![change-002-1.png](change-002-1.png)

## skills/pageguide/scripts/pr_evidence.py

Build a commit-pinned review for every changed file. Combine code images, optional diagrams and PDF passages, and honest behavior coverage labels in local HTML and PageGuide collections.

[Full diff](change-003.diff)

![change-003-1.png](change-003-1.png)

![change-003-2.png](change-003-2.png)

![change-003-3.png](change-003-3.png)

![change-003-4.png](change-003-4.png)

![change-003-5.png](change-003-5.png)

![change-003-6.png](change-003-6.png)

![change-003-7.png](change-003-7.png)

![change-003-8.png](change-003-8.png)

![change-003-9.png](change-003-9.png)

![change-003-10.png](change-003-10.png)

## skills/pageguide/scripts/pr_render.py

Export a static PageGuide-style workspace: file tree, syntax-accented source with actual old/new line numbers, and a connected annotation card. Preserve every diff line across pages.

[Full diff](change-004.diff)

![change-004-1.png](change-004-1.png)

![change-004-2.png](change-004-2.png)

![change-004-3.png](change-004-3.png)

![change-004-4.png](change-004-4.png)

![change-004-5.png](change-004-5.png)

![change-004-6.png](change-004-6.png)

## skills/pageguide/scripts/pr_visuals.py

Reuse the diagram skill renderer and exact-quote PDF highlighting. Check diagram sources against the reviewed commit; preserve original PDF pages and add arrows to selected passages.

[Full diff](change-005.diff)

![change-005-1.png](change-005-1.png)

![change-005-2.png](change-005-2.png)

![change-005-3.png](change-005-3.png)

![change-005-4.png](change-005-4.png)

## tests/test_pr_evidence.py

Test diff coverage, source numbers, authored notes, diagram commit checks, stale attachments, and before/after PDF passage arrows using explicit fixtures.

[Full diff](change-006.diff)

![change-006-1.png](change-006-1.png)

![change-006-2.png](change-006-2.png)

![change-006-3.png](change-006-3.png)

![change-006-4.png](change-006-4.png)

![change-006-5.png](change-006-5.png)

![change-006-6.png](change-006-6.png)

![change-006-7.png](change-006-7.png)

![change-006-8.png](change-006-8.png)

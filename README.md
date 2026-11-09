# PR #85 — labelled PDF arrows and workspace evidence

Source commit: `1b4400de00079cc499733cba55dc008341cd9041`.

[Captured test output: 96 passing tests](tests.log)

## Before and after PDF passages

These are generated fixtures, not changed repository PDFs. The exact selected text differs: $100 -> $125.

![Focused before/after comparison](change-006-pdf-comparison.png)

[Full before page](change-006-visual-1.png) · [Full after page](change-006-visual-2.png)

## Source-backed architecture

![Architecture](change-004-visual-0.png)

Scoped authored architecture, not a runtime trace or complete call graph.
Source check: 0 errors; structural checker flags 5 possible missing module-wide relationships.

## All changed code

Static exports with file trees, source line numbers, and explanation cards; not runtime proof.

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

![change-001-10.png](change-001-10.png)

## skills/pageguide/scripts/pageguide.py

Route the new pr subcommand to the local PR evidence builder. Existing diff commands keep their current behavior.

[Full diff](change-002.diff)

![change-002-1.png](change-002-1.png)

## skills/pageguide/scripts/pr_callout.py

Use the same labelled, outlined orange arrow style as web evidence. Clearly label BEFORE/AFTER pages, compare focused passages, and report identical selected quotes rather than implying a change.

[Full diff](change-003.diff)

![change-003-1.png](change-003-1.png)

![change-003-2.png](change-003-2.png)

![change-003-3.png](change-003-3.png)

![change-003-4.png](change-003-4.png)

![change-003-5.png](change-003-5.png)

## skills/pageguide/scripts/pr_evidence.py

Build a commit-pinned review for every changed file. Combine code images, optional diagrams and PDF passages, and honest behavior coverage labels in local HTML and PageGuide collections.

[Full diff](change-004.diff)

![change-004-1.png](change-004-1.png)

![change-004-2.png](change-004-2.png)

![change-004-3.png](change-004-3.png)

![change-004-4.png](change-004-4.png)

![change-004-5.png](change-004-5.png)

![change-004-6.png](change-004-6.png)

![change-004-7.png](change-004-7.png)

![change-004-8.png](change-004-8.png)

![change-004-9.png](change-004-9.png)

![change-004-10.png](change-004-10.png)

![change-004-11.png](change-004-11.png)

## skills/pageguide/scripts/pr_render.py

Export a static PageGuide-style workspace: file tree, syntax-accented source with actual old/new line numbers, and a connected annotation card. Preserve every diff line across pages.

[Full diff](change-005.diff)

![change-005-1.png](change-005-1.png)

![change-005-2.png](change-005-2.png)

![change-005-3.png](change-005-3.png)

![change-005-4.png](change-005-4.png)

![change-005-5.png](change-005-5.png)

![change-005-6.png](change-005-6.png)

## skills/pageguide/scripts/pr_visuals.py

Reuse the diagram skill renderer and exact-quote PDF highlighting. Check diagram sources against the reviewed commit; preserve original PDF pages and add arrows to selected passages.

[Full diff](change-006.diff)

![change-006-1.png](change-006-1.png)

![change-006-2.png](change-006-2.png)

![change-006-3.png](change-006-3.png)

![change-006-4.png](change-006-4.png)

## tests/test_pr_evidence.py

Test diff coverage, source numbers, authored notes, diagram commit checks, stale attachments, and before/after PDF passage arrows using explicit fixtures.

[Full diff](change-007.diff)

![change-007-1.png](change-007-1.png)

![change-007-2.png](change-007-2.png)

![change-007-3.png](change-007-3.png)

![change-007-4.png](change-007-4.png)

![change-007-5.png](change-007-5.png)

![change-007-6.png](change-007-6.png)

![change-007-7.png](change-007-7.png)

![change-007-8.png](change-007-8.png)

![change-007-9.png](change-007-9.png)

![change-007-10.png](change-007-10.png)

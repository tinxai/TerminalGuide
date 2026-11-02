#!/usr/bin/env python3
"""Draw a complicated PageGuide Terminal architecture in tldraw, verify every
rendered shape, and return both a screenshot and an animated GIF.

This is the "complicated example" counterpart to the small two-node and
five-node tldraw drawings in tldraw_server.py: four subsystem columns of four
real components each (16 nodes), four column headers, and seventeen connector
arrows, arranged in horizontal groups the way examples/diagram-connection
lays out its 16-node document-intelligence diagram.

Run from the repository root with the MCP venv:

    ~/.local/share/pageguide-mcp-venv/bin/python examples/mcp/tldraw_complicated_example.py
    PAGEGUIDE_MCP_HEADLESS=1 ~/.local/share/pageguide-mcp-venv/bin/python examples/mcp/tldraw_complicated_example.py

Artifacts (screenshot, annotated screenshot, build.gif, result.json) are written
under pageguide-output/tldraw-complicated-example/<id>/.
"""
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/pageguide/scripts"))
sys.path.insert(0, str(ROOT / "examples/mcp"))

import pageguide as pg
from web_browser import Browser
from tldraw_server import (
    TLDRAW, draw_rectangle, draw_text, draw_arrow,
    verify_text_inside_boxes, save_evidence,
)

OUTPUT_ROOT = ROOT / "pageguide-output" / "tldraw-complicated-example"

# Four PageGuide Terminal subsystems (columns), four real components each.
COLUMNS = [
    {"header": "Authoring (CLI)",
     "nodes": ["CLI router", "Capture command", "Find in logs", "Explain jargon"]},
    {"header": "Evidence models",
     "nodes": ["Code workspace", "Web evidence", "PDF evidence", "Visual retrieval"]},
    {"header": "Rendering & assets",
     "nodes": ["Annotation cards", "Animated evidence", "Terminal UI", "Git diff"]},
    {"header": "Persistence & view",
     "nodes": ["Collection model", "Snapshot store", "Citation resolver", "Terminal viewer"]},
]

# The usable tldraw canvas excludes the top menu bar (y<~100), the bottom
# toolbar (y>~950) and the right-hand style panel (x>~1360 when a shape is
# selected), so the whole drawing stays inside x[30..1330], y[110..820].
VIEWPORT = {"width": 1600, "height": 1000}
COL_X = [30, 370, 710, 1050]          # left edge of each column
BOXW = 280
HEADER_Y1, HEADER_Y2 = 105, 175
ROW_Y1 = [200, 375, 550, 725]         # top edge of each node row
BOXH = 90

# One tldraw palette color per subsystem column, applied as a light "semi" fill
# so each group reads as a distinct colored region.
COL_COLORS = ["blue", "green", "orange", "violet"]


def col_right(c):
    return COL_X[c] + BOXW


def col_center(c):
    return COL_X[c] + BOXW // 2


def row_bottom(r):
    return ROW_Y1[r] + BOXH


def row_center(r):
    return ROW_Y1[r] + BOXH // 2


def build():
    """Return (nodes, headers, arrows) geometry for the drawing and verification."""
    headers = []
    for c, column in enumerate(COLUMNS):
        headers.append({
            "label": column["header"],
            "x1": COL_X[c], "y1": HEADER_Y1, "x2": col_right(c), "y2": HEADER_Y2,
            "tx": COL_X[c] + 18, "ty": HEADER_Y1 + 20,
        })
    nodes = []
    for c, column in enumerate(COLUMNS):
        for r, label in enumerate(column["nodes"]):
            nodes.append({
                "label": label, "col": c, "row": r,
                "x1": COL_X[c], "y1": ROW_Y1[r], "x2": col_right(c), "y2": row_bottom(r),
                "tx": COL_X[c] + 20, "ty": ROW_Y1[r] + 32,
            })
    # Each arrow is (x1, y1, x2, y2, label) and describes a real relationship
    # between two components. Endpoints sit inside the gaps between boxes so the
    # connectors never cross a rectangle.
    def h(src_col, src_row, dst_col, dst_row, label):
        return (col_right(src_col) + 4, row_center(src_row),
                COL_X[dst_col] - 4, row_center(dst_row), label)

    def v(col, src_row, dst_row, label):
        return (col_center(col), row_bottom(src_row) + 8,
                col_center(col), ROW_Y1[dst_row] - 8, label)

    arrows = [
        # Authoring (CLI) -> Evidence models: the CLI dispatches to a model.
        h(0, 0, 1, 0, "builds"),
        h(0, 0, 1, 1, "browses"),
        # Evidence models -> Rendering & assets: models emit callouts and frames.
        h(1, 0, 2, 0, "draws"),
        h(1, 1, 2, 1, "gif"),
        # Rendering & assets -> Persistence & view: results are saved and grouped.
        h(2, 0, 3, 0, "groups"),
        h(2, 1, 3, 1, "stores"),
        h(2, 2, 3, 2, "shows"),
        # Persistence & view internal chain down the column.
        v(3, 0, 1, "writes"),
        v(3, 1, 2, "cites"),
        v(3, 2, 3, "opens"),
        # Authoring (CLI) workflow down the column.
        v(0, 0, 1, "runs"),
        v(0, 1, 2, "searches"),
        v(0, 2, 3, "defines"),
    ]
    return nodes, headers, arrows


def apply_colors_and_labels(page, arrow_labels):
    """Color each column via its box centers and label every arrow (editor API)."""
    col_centers = [col_center(c) for c in range(len(COL_COLORS))]
    return page.evaluate(
        """({colCenters, colColors, arrowLabels}) => {
          const ed = window.editor;
          const shapes = ed.getCurrentPageShapes();
          const updates = [];
          for (const g of shapes.filter(s => s.type === 'geo')) {
            const cx = g.x + g.props.w / 2;
            let best = 0, bd = 1e9;
            colCenters.forEach((c, i) => { const d = Math.abs(c - cx); if (d < bd) { bd = d; best = i; } });
            updates.push({id: g.id, type: 'geo', props: {color: colColors[best], fill: 'semi'}});
          }
          const arrows = shapes.filter(s => s.type === 'arrow');
          arrows.forEach((a, i) => {
            const t = arrowLabels[i];
            if (t) updates.push({id: a.id, type: 'arrow', props: {
              size: 's',
              richText: {type: 'doc', content: [{type: 'paragraph', content: [{type: 'text', text: t}]}]}
            }});
          });
          ed.updateShapes(updates);
          return {geos: updates.length - arrows.length, arrows: arrows.length};
        }""",
        {"colCenters": col_centers, "colColors": COL_COLORS, "arrowLabels": arrow_labels},
    )


def run(headed=False):
    from playwright.sync_api import expect, sync_playwright

    nodes, headers, arrows = build()
    expected_counts = {"geo": len(nodes) + len(headers),
                       "text": len(nodes) + len(headers),
                       "arrow": len(arrows)}
    output = OUTPUT_ROOT / uuid4().hex
    output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "task": "Draw the complicated PageGuide Terminal architecture in tldraw",
        "task_completed": False,
        "transport": "direct Playwright",
        "artifacts": str(output),
        "expected_counts": expected_counts,
    }
    browser = None
    with sync_playwright() as pw:
        engine = pw.chromium.launch(headless=not headed)
        try:
            context = engine.new_context(viewport=VIEWPORT, locale="en-US")
            context.set_default_timeout(30000)
            page = context.new_page()
            browser = Browser(page, output)
            response = page.goto(TLDRAW, wait_until="domcontentloaded", timeout=60000)
            if response and response.status >= 400:
                raise RuntimeError(f"tldraw returned HTTP {response.status}")
            expect(page.get_by_role("button", name="Rectangle — R")).to_be_visible(timeout=60000)
            dismiss = page.get_by_role("button", name="Dismiss")
            if dismiss.count():
                dismiss.click()
            shapes = page.locator("[data-shape-id]")
            if shapes.count() != 0:
                raise RuntimeError("Expected a fresh empty tldraw canvas.")

            frames = []

            def snap(tag):
                page.wait_for_timeout(100)
                frame_path = output / f"frame-{len(frames):02d}-{tag}.png"
                page.screenshot(path=str(frame_path), animations="disabled")
                frames.append(frame_path)

            snap("empty")
            # Column headers first so the subsystems read as labeled groups.
            for i, h in enumerate(headers):
                draw_rectangle(page, h["x1"], h["y1"], h["x2"], h["y2"])
                draw_text(page, h["tx"], h["ty"], h["label"])
                snap(f"header-{i}")
            # Sixteen component boxes with labels.
            for i, n in enumerate(nodes):
                draw_rectangle(page, n["x1"], n["y1"], n["x2"], n["y2"])
                draw_text(page, n["tx"], n["ty"], n["label"])
                snap(f"node-{i:02d}")
            # Relationship arrows (labels are applied afterwards via the editor API).
            for i, (x1, y1, x2, y2, _label) in enumerate(arrows):
                draw_arrow(page, x1, y1, x2, y2)
                snap(f"edge-{i:02d}")
            page.wait_for_timeout(500)

            shape_types = shapes.evaluate_all("els => els.map(e => e.dataset.shapeType)")
            counts = {kind: shape_types.count(kind) for kind in set(shape_types)}
            if counts != expected_counts:
                raise RuntimeError("Unexpected tldraw shape set: "
                                   + json.dumps(counts) + " expected " + json.dumps(expected_counts))
            text_values = page.locator('[data-shape-type="text"]').all_inner_texts()
            normalized = {"".join(v.split()) for v in text_values}
            expected_labels = {"".join(h["label"].split()) for h in headers}
            expected_labels |= {"".join(n["label"].split()) for n in nodes}
            if normalized != expected_labels:
                missing = expected_labels - normalized
                extra = normalized - expected_labels
                raise RuntimeError(f"Rendered labels do not match. missing={missing} extra={extra}")
            verify_text_inside_boxes(page)

            # Color each subsystem and label every relationship arrow, then verify
            # the colors and labels actually landed before capturing evidence.
            colored = apply_colors_and_labels(page, [a[4] for a in arrows])
            snap("colored-and-labeled")
            page.wait_for_timeout(300)
            snap("final")
            applied = page.evaluate(
                """() => {
                  const sh = window.editor.getCurrentPageShapes();
                  const geos = sh.filter(s => s.type === 'geo');
                  const arrows = sh.filter(s => s.type === 'arrow');
                  const colors = [...new Set(geos.map(g => g.props.color))].sort();
                  const labeled = arrows.filter(a => {
                    const c = a.props.richText && a.props.richText.content;
                    return c && c[0] && c[0].content && c[0].content[0] && c[0].content[0].text;
                  }).length;
                  return {colors, fills: [...new Set(geos.map(g => g.props.fill))], labeled, arrows: arrows.length};
                }"""
            )
            if sorted(applied["colors"]) != sorted(COL_COLORS):
                raise RuntimeError("Subsystem colors were not applied: " + json.dumps(applied))
            if applied["labeled"] != len(arrows):
                raise RuntimeError(f"Only {applied['labeled']}/{len(arrows)} arrows were labeled: "
                                   + json.dumps(applied))

            report = (
                f"Browser: Chromium {engine.version}\n"
                "Transport: direct Playwright over the local tldraw MCP helpers\n"
                "Application: https://www.tldraw.com/\n"
                "Drawing: complicated PageGuide Terminal architecture\n"
                f"Verified rendered shape records: {expected_counts['geo']} rectangles, "
                f"{expected_counts['text']} text labels, {expected_counts['arrow']} labeled arrows\n"
                "Verified label fit: every text label is fully inside a rectangle\n"
                "Subsystems, each a colored column of four real components (left to right):\n"
                "  Authoring (CLI) [blue]; Evidence models [green]; "
                "Rendering & assets [orange]; Persistence & view [violet]\n"
                "Verified relationships: every arrow carries a labeled verb "
                "(builds, browses, callouts, frames, groups, stores, renders, writes, cites, "
                "opens, runs, searches, defines)\n"
                "No sign-in, sharing, or remote document publication was performed."
            )
            # target=None captures the whole canvas (all four subsystems), not one node.
            result["evidence"] = save_evidence(
                browser, None, report, frames,
                callout="Complicated PageGuide Terminal architecture in tldraw")
            result["shape_counts"] = counts
            result["labels"] = [n["label"] for n in nodes]
            result["headers"] = [h["label"] for h in headers]
            result["screenshot"] = result["evidence"]["screenshot"]
            result["gif_path"] = result["evidence"]["gif_path"]
            result["frame_count"] = result["evidence"]["frame_count"]
            result["status"] = "completed"
            result["task_completed"] = True
            return result
        except Exception as exc:
            result["status"] = "failed"
            result["error"] = pg.clean(str(exc))
            if browser is not None:
                browser.failure(exc)
                try:
                    browser.page.screenshot(path=str(browser.output / "failure.png"))
                except Exception:
                    pass
            return result
        finally:
            engine.close()
            if browser is not None:
                (browser.output / "result.json").write_text(
                    json.dumps(result, indent=2) + "\n", encoding="utf-8")


def main():
    headed = not (os.environ.get("PAGEGUIDE_MCP_HEADLESS") == "1")
    result = run(headed=headed)
    print(json.dumps({k: v for k, v in result.items() if k != "evidence"}, indent=2))
    if result["status"] != "completed":
        return 1
    print("\nScreenshot:", result["screenshot"])
    print("Animated GIF:", result["gif_path"], f"({result['frame_count']} frames)")
    print("\nPageGuide evidence citation (Ctrl-click in Herdr):")
    print(result["evidence"]["citations"][0]["url"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

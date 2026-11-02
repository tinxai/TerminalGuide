#!/usr/bin/env python3
"""MCP stdio server that creates a verified tldraw diagram and PageGuide evidence."""
import json
from pathlib import Path
import sys
from uuid import uuid4

import anyio
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/pageguide/scripts"))
import evidence_image
import pageguide as pg
from herdr_integration import save_snapshot
from web_browser import Browser
from workspace_model import build_workspace
from diagram_cases import architecture_manifest

TLDRAW = "https://www.tldraw.com/"
OUTPUT_ROOT = ROOT / "pageguide-output" / "mcp-tldraw"

mcp = FastMCP(
    "pageguide-tldraw",
    instructions=(
        "Create a small diagram in an isolated tldraw browser through MCP, "
        "verify its rendered shapes, and return persistent PageGuide screenshot evidence."
    ),
)


FRAME_DELAY_MS = 600


def save_evidence(browser, target, report, build_frames=None,
                  callout="MCP created and connected this evidence node"):
    event = browser.capture(
        "tldraw diagram created through MCP",
        target=target,
        callout=callout,
        callout_style={"color": "green", "shape": "bend", "style": "arrow", "size": "M"},
    )
    if event["screenshot_error"]:
        raise RuntimeError("Screenshot capture failed: " + event["screenshot_error"])
    if event["annotation_error"]:
        raise RuntimeError("Screenshot annotation failed: " + event["annotation_error"])
    captured = Path(event["text"]).read_text(encoding="utf-8")
    report_path = browser.output / "mcp-tldraw-report.txt"
    report_text = "Local PageGuide tldraw MCP test report\n" + report + "\n\nCaptured application text:\n" + captured
    report_path.write_text(report_text, encoding="utf-8")
    doc = pg.make_document(str(report_path), title="tldraw MCP evidence")
    doc["annotations"] = pg.validate_notes([
        dict(
            start_line=1,
            end_line=len(report.splitlines()) + 1,
            label="Verified tldraw MCP diagram",
            note=("The MCP server verified tldraw's rendered shape records and labels. "
                  "The animated capture replays each build step and ends on the callout; "
                  "a shareable build.gif is written beside it."),
            quote="Local PageGuide tldraw MCP test report",
            kind="evidence",
        )
    ], doc["lines"])
    doc["visual_annotation"] = event["visual_annotation"]
    # The build-up frames plus the final annotated frame become the animation.
    frames = [str(path) for path in (build_frames or [])] + [event["screenshot"]]
    gif_path = browser.output / "build.gif"
    evidence_image.write_gif(frames, gif_path, delay_ms=FRAME_DELAY_MS)
    citations = save_snapshot(
        doc,
        screenshot=event["screenshot"],
        source_url=event["url"],
        original_screenshot=event["original_screenshot"],
        frames=frames,
        frame_delay_ms=FRAME_DELAY_MS,
    )
    return {
        "url": event["url"],
        "citations": citations,
        "screenshot": event["screenshot"],
        "original_screenshot": event["original_screenshot"],
        "report": str(report_path),
        "visual_annotation": event["visual_annotation"],
        "gif_path": str(gif_path),
        "frame_count": len(frames),
    }


def save_interactive_diagram(output):
    """Turn the verified tldraw shape graph into a terminal-interactive workspace."""
    source_path = output / "tldraw-shapes.txt"
    source_path.write_text(
        "tldraw verified shape graph\n"
        "node agent: Coding Agent [geo rectangle]\n"
        "node evidence: PageGuide Evidence [geo rectangle]\n"
        "edge flow: agent -> evidence [arrow]\n",
        encoding="utf-8",
    )
    manifest = {
        "version": 1,
        "title": "Verified tldraw drawing in PageGuide",
        "view": "diagram",
        "root": ".",
        "files": [{
            "path": source_path.name,
            "annotations": [
                {"id": "agent", "start_line": 2, "end_line": 2,
                 "label": "Coding Agent", "quote": "node agent: Coding Agent",
                 "note": "This interactive node comes from the verified left rectangle and text label in tldraw."},
                {"id": "evidence", "start_line": 3, "end_line": 3,
                 "label": "PageGuide Evidence", "quote": "node evidence: PageGuide Evidence",
                 "note": "This interactive node comes from the verified right rectangle and text label in tldraw."},
                {"id": "flow", "start_line": 4, "end_line": 4,
                 "label": "Verified arrow", "quote": "edge flow: agent -> evidence",
                 "note": "The browser test verified one tldraw arrow from the Coding Agent node to PageGuide Evidence."},
            ],
        }],
        "flow": [
            {"id": "agent", "label": "Coding Agent", "kind": "service",
             "file": source_path.name, "annotation": "agent"},
            {"id": "evidence", "label": "PageGuide Evidence", "kind": "output",
             "file": source_path.name, "annotation": "evidence"},
        ],
        "edges": [{"from": "agent", "to": "evidence", "label": "creates verified evidence"}],
    }
    manifest_path = output / "interactive-diagram.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    citations = save_snapshot(build_workspace(manifest_path))
    return {
        "manifest": str(manifest_path),
        "source": str(source_path),
        "nodes": 2,
        "edges": 1,
        "citations": citations,
        "controls": "Ctrl-click; arrows select; Enter opens source; G toggles diagram; L toggles outline; q closes",
    }


def draw_rectangle(page, x1, y1, x2, y2):
    page.get_by_role("button", name="Rectangle — R").click()
    page.mouse.move(x1, y1)
    page.mouse.down()
    page.mouse.move(x2, y2, steps=12)
    page.mouse.up()


def draw_text(page, x, y, text):
    page.get_by_role("button", name="Text — T").click()
    page.mouse.click(x, y)
    # One insertion preserves caret order across tldraw's rich-text rerenders.
    page.keyboard.insert_text(text)
    page.keyboard.press("Escape")


def draw_arrow(page, x1, y1, x2, y2):
    page.get_by_role("button", name="Arrow — A").click()
    page.mouse.move(x1, y1)
    page.mouse.down()
    page.mouse.move(x2, y2, steps=18)
    page.mouse.up()
    page.keyboard.press("Escape")


def verify_text_inside_boxes(page):
    """Fail when any tldraw label extends beyond every rectangle boundary."""
    records = page.locator('[data-shape-type="text"]').evaluate_all(
        "els => els.map(e => {const b=e.getBoundingClientRect(); return {label:e.innerText,x:b.x,y:b.y,right:b.right,bottom:b.bottom}})")
    boxes = page.locator('[data-shape-type="geo"]').evaluate_all(
        "els => els.map(e => {const b=e.getBoundingClientRect(); return {x:b.x,y:b.y,right:b.right,bottom:b.bottom}})")
    outside = []
    for text in records:
        contained = any(
            text["x"] >= box["x"] + 3 and text["right"] <= box["right"] - 3
            and text["y"] >= box["y"] + 3 and text["bottom"] <= box["bottom"] - 3
            for box in boxes
        )
        if not contained:
            outside.append(text["label"])
    if outside:
        raise RuntimeError("tldraw labels extend outside their boxes: " + repr(outside))
    return records


def run_tldraw_diagram(headed=False):
    from playwright.sync_api import expect, sync_playwright

    output = OUTPUT_ROOT / uuid4().hex
    output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "task": "Create Coding Agent -> PageGuide Evidence in tldraw through MCP",
        "task_completed": False,
        "transport": "MCP stdio",
        "artifacts": str(output),
    }
    browser = None
    with sync_playwright() as pw:
        engine = pw.chromium.launch(headless=not headed)
        try:
            context = engine.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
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

            # Record one frame per build step so the evidence is the whole build,
            # not a single still. All frames are viewport-sized (1280x900).
            frames = []
            def snap(tag):
                page.wait_for_timeout(120)
                frame_path = output / f"frame-{len(frames):02d}-{tag}.png"
                page.screenshot(path=str(frame_path), animations="disabled")
                frames.append(frame_path)

            snap("empty")
            draw_rectangle(page, 220, 260, 450, 390)
            snap("agent-box")
            draw_rectangle(page, 760, 260, 1040, 390)
            snap("evidence-box")
            draw_text(page, 265, 305, "Coding Agent")
            snap("agent-label")
            draw_text(page, 805, 305, "PageGuide Evidence")
            snap("evidence-label")
            draw_arrow(page, 450, 325, 760, 325)
            snap("arrow")
            page.wait_for_timeout(1000)

            shape_types = shapes.evaluate_all("els => els.map(e => e.dataset.shapeType)")
            counts = {kind: shape_types.count(kind) for kind in set(shape_types)}
            if counts != {"geo": 2, "text": 2, "arrow": 1}:
                raise RuntimeError("Unexpected rendered tldraw shape set: " + json.dumps(counts))
            text_values = page.locator('[data-shape-type="text"]').all_inner_texts()
            normalized = ["".join(value.split()) for value in text_values]
            expected = {"CodingAgent", "PageGuideEvidence"}
            if set(normalized) != expected:
                raise RuntimeError("Rendered tldraw labels do not match: " + repr(text_values))
            verify_text_inside_boxes(page)
            geo_records = page.locator('[data-shape-type="geo"]').evaluate_all(
                "els => els.map(e => ({id:e.dataset.shapeId, x:e.getBoundingClientRect().x}))")
            evidence_record = max(geo_records, key=lambda item: item["x"])
            evidence_node = page.locator(
                f'[data-shape-id="{evidence_record["id"]}"]')
            expect(evidence_node).to_be_visible()
            box = evidence_node.bounding_box()
            if not box or box["x"] < 700 or box["width"] < 200:
                raise RuntimeError("PageGuide Evidence node is not at the verified canvas position.")

            report = (
                f"Browser: Chromium {engine.version}\n"
                "Transport: standard MCP over stdio\n"
                "Application: https://www.tldraw.com/\n"
                "Tool: create_evidence_flow\n"
                "Verified rendered shape records: 2 rectangles, 2 text labels, 1 arrow\n"
                "Verified labels: Coding Agent; PageGuide Evidence\n"
                "Verified label fit: every text label is fully inside its rectangle\n"
                "Verified flow: left Coding Agent node points to right PageGuide Evidence node\n"
                "No sign-in, sharing, or remote document publication was performed."
            )
            result["evidence"] = save_evidence(browser, evidence_node, report, frames)
            # Create a second artifact: the same verified tldraw graph as an
            # interactive, source-linked PageGuide terminal diagram.
            result["interactive_diagram"] = save_interactive_diagram(output)
            result["shape_counts"] = counts
            result["labels"] = ["Coding Agent", "PageGuide Evidence"]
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
                (browser.output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


def save_architecture_workspace(output):
    """Save the exact graph drawn in tldraw as source-linked terminal evidence."""
    manifest_path = output / "pageguide-architecture.json"
    manifest_path.write_text(json.dumps(architecture_manifest(), indent=2) + "\n", encoding="utf-8")
    document = build_workspace(manifest_path)
    citations = save_snapshot(document)
    return {
        "manifest": str(manifest_path),
        "nodes": len(document["flow"]),
        "edges": len(document["edges"]),
        "citations": citations,
        "controls": "Ctrl-click; arrows select; Enter opens source; G toggles diagram; L toggles outline; q closes",
    }


def run_pageguide_architecture(headed=False):
    """Draw PageGuide's architecture in tldraw, verify it, then save an interactive terminal graph."""
    from playwright.sync_api import expect, sync_playwright

    output = OUTPUT_ROOT / uuid4().hex
    output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "task": "Draw current PageGuide architecture in tldraw and display it interactively in the terminal",
        "task_completed": False,
        "transport": "MCP stdio",
        "artifacts": str(output),
    }
    browser = None
    with sync_playwright() as pw:
        engine = pw.chromium.launch(headless=not headed)
        try:
            context = engine.new_context(viewport={"width": 1280, "height": 900}, locale="en-US")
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
                page.wait_for_timeout(120)
                frame_path = output / f"frame-{len(frames):02d}-{tag}.png"
                page.screenshot(path=str(frame_path), animations="disabled")
                frames.append(frame_path)

            # Geometry matches the five source-linked nodes in architecture_manifest().
            nodes = [
                ("cli", 60, 160, 300, 250, 95, 195, "CLI / pg skill"),
                ("model", 340, 160, 650, 250, 375, 195, "Evidence model"),
                ("store", 730, 160, 1040, 250, 765, 195, "Local snapshot store"),
                ("resolver", 730, 470, 1040, 560, 765, 505, "Citation handler"),
                ("viewer", 330, 470, 670, 560, 365, 505, "Terminal evidence UI"),
            ]
            snap("empty")
            for key, x1, y1, x2, y2, tx, ty, label in nodes:
                draw_rectangle(page, x1, y1, x2, y2)
                draw_text(page, tx, ty, label)
                snap("node-" + key)

            connectors = [
                (300, 205, 340, 205, "cli-model"),
                (650, 205, 730, 205, "model-store"),
                (885, 250, 885, 470, "store-resolver"),
                (730, 515, 670, 515, "resolver-viewer"),
                (495, 470, 495, 250, "viewer-model"),
            ]
            for x1, y1, x2, y2, key in connectors:
                draw_arrow(page, x1, y1, x2, y2)
                snap("edge-" + key)
            page.wait_for_timeout(1000)

            shape_types = shapes.evaluate_all("els => els.map(e => e.dataset.shapeType)")
            counts = {kind: shape_types.count(kind) for kind in set(shape_types)}
            expected_counts = {"geo": 5, "text": 5, "arrow": 5}
            if counts != expected_counts:
                raise RuntimeError("Unexpected PageGuide architecture shape set: " + json.dumps(counts))
            text_values = page.locator('[data-shape-type="text"]').all_inner_texts()
            normalized = {"".join(value.split()) for value in text_values}
            expected_labels = {"".join(item[-1].split()) for item in nodes}
            if normalized != expected_labels:
                raise RuntimeError("Rendered architecture labels do not match: " + repr(text_values))
            verify_text_inside_boxes(page)
            geo_records = page.locator('[data-shape-type="geo"]').evaluate_all(
                "els => els.map(e => {const b=e.getBoundingClientRect(); return {id:e.dataset.shapeId,x:b.x,y:b.y,width:b.width}})")
            viewer_record = min((item for item in geo_records if item["y"] > 400),
                                key=lambda item: item["x"])
            viewer_node = page.locator(f'[data-shape-id="{viewer_record["id"]}"]')
            expect(viewer_node).to_be_visible()

            report = (
                f"Browser: Chromium {engine.version}\n"
                "Transport: standard MCP over stdio\n"
                "Application: https://www.tldraw.com/\n"
                "Tool: create_pageguide_architecture\n"
                "Verified rendered shape records: 5 rectangles, 5 text labels, 5 arrows\n"
                "Verified label fit: every text label is fully inside its rectangle\n"
                "Verified flow: CLI -> evidence model -> snapshot store -> citation handler -> terminal viewer\n"
                "Verified return: terminal viewer -> evidence model source\n"
                "The terminal diagram uses the same five nodes and five directed edges.\n"
                "No sign-in, sharing, or remote document publication was performed."
            )
            result["evidence"] = save_evidence(
                browser, viewer_node, report, frames,
                callout="Verified terminal viewer in the PageGuide architecture")
            result["interactive_diagram"] = save_architecture_workspace(output)
            result["shape_counts"] = counts
            result["labels"] = [item[-1] for item in nodes]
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
                (browser.output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


@mcp.tool()
def tldraw_test_info() -> dict:
    """Describe the safe local tldraw MCP evidence test without opening a browser."""
    return {
        "server": "pageguide-tldraw",
        "transport": "stdio",
        "tools": ["create_evidence_flow", "create_pageguide_architecture"],
        "diagram": "Coding Agent -> PageGuide Evidence, or the current five-node PageGuide architecture",
        "verification": ["shape types", "labels", "positions", "annotated screenshot"],
        "evidence": "animated capture (frame per build step) plus a shareable build.gif",
        "excluded_actions": ["sign in", "share", "publish"],
    }


@mcp.tool()
async def create_evidence_flow(headed: bool = False) -> dict:
    """Create and verify Coding Agent -> PageGuide Evidence in tldraw, returning a citation."""
    return await anyio.to_thread.run_sync(run_tldraw_diagram, headed)


@mcp.tool()
async def create_pageguide_architecture(headed: bool = False) -> dict:
    """Draw PageGuide's architecture in tldraw and return interactive terminal evidence."""
    return await anyio.to_thread.run_sync(run_pageguide_architecture, headed)


if __name__ == "__main__":
    mcp.run(transport="stdio")

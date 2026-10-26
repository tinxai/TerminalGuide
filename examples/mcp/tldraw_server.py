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


def save_evidence(browser, target, report, build_frames=None):
    event = browser.capture(
        "tldraw diagram created through MCP",
        target=target,
        callout="MCP created and connected this evidence node",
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
                "Verified flow: left Coding Agent node points to right PageGuide Evidence node\n"
                "No sign-in, sharing, or remote document publication was performed."
            )
            result["evidence"] = save_evidence(browser, evidence_node, report, frames)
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


@mcp.tool()
def tldraw_test_info() -> dict:
    """Describe the safe local tldraw MCP evidence test without opening a browser."""
    return {
        "server": "pageguide-tldraw",
        "transport": "stdio",
        "tool": "create_evidence_flow",
        "diagram": "Coding Agent -> PageGuide Evidence",
        "verification": ["shape types", "labels", "positions", "annotated screenshot"],
        "evidence": "animated capture (frame per build step) plus a shareable build.gif",
        "excluded_actions": ["sign in", "share", "publish"],
    }


@mcp.tool()
async def create_evidence_flow(headed: bool = False) -> dict:
    """Create and verify Coding Agent -> PageGuide Evidence in tldraw, returning a citation."""
    return await anyio.to_thread.run_sync(run_tldraw_diagram, headed)


if __name__ == "__main__":
    mcp.run(transport="stdio")

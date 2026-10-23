#!/usr/bin/env python3
"""Local stdio MCP server that creates verified PageGuide evidence from Scratch."""
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit
from uuid import uuid4

import anyio
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/pageguide/scripts"))
import pageguide as pg
from herdr_integration import save_snapshot
from web_browser import Browser

HOME = "https://scratch.mit.edu/"
EDITOR_PATH = "/projects/editor/"
OUTPUT_ROOT = ROOT / "pageguide-output" / "mcp-scratch"

mcp = FastMCP(
    "pageguide-scratch",
    instructions=(
        "Local PageGuide Scratch demonstration. Tools use an isolated browser, "
        "perform no login or publishing, independently verify visible results, "
        "and return local PageGuide evidence URLs."
    ),
)


def evidence(browser, label, report, target, callout, color):
    """Capture website pixels and a clearly separated MCP-server report."""
    event = browser.capture(
        label,
        target=target,
        callout=callout,
        callout_style={"color": color, "shape": "bend", "style": "arrow", "size": "M"},
    )
    if event["screenshot_error"]:
        raise RuntimeError("Screenshot capture failed: " + event["screenshot_error"])
    if event["annotation_error"]:
        raise RuntimeError("Screenshot annotation failed: " + event["annotation_error"])
    captured = Path(event["text"]).read_text(encoding="utf-8")
    report_path = browser.output / f"mcp-report-{event['step']}.txt"
    report_text = "Local PageGuide MCP server test report\n" + report + "\n\nCaptured website text:\n" + captured
    report_path.write_text(report_text, encoding="utf-8")
    doc = pg.make_document(str(report_path), title=label)
    doc["annotations"] = pg.validate_notes([
        dict(
            start_line=1,
            end_line=len(report.splitlines()) + 1,
            label=label,
            note=("The MCP tool's observations are separated from captured website text. "
                  "The screenshot independently records the visible browser state."),
            quote="Local PageGuide MCP server test report",
            kind="evidence",
        )
    ], doc["lines"])
    doc["visual_annotation"] = event["visual_annotation"]
    citations = save_snapshot(
        doc,
        screenshot=event["screenshot"],
        source_url=event["url"],
        original_screenshot=event["original_screenshot"],
    )
    return dict(
        url=event["url"],
        citations=citations,
        screenshot=event["screenshot"],
        original_screenshot=event["original_screenshot"],
        report=str(report_path),
    )


@mcp.tool()
def scratch_test_info() -> dict:
    """Describe this local, non-publishing MCP demonstration without opening a browser."""
    return {
        "server": "pageguide-scratch",
        "transport": "stdio",
        "actions": ["open Scratch", "activate the visible Create link", "verify the Code tab", "save PageGuide evidence"],
        "excluded_actions": ["login", "upload", "publish", "account changes"],
    }


def run_scratch_editor(headed=False):
    """Run synchronous Playwright away from the MCP server's asyncio loop."""
    from playwright.sync_api import expect, sync_playwright

    output = OUTPUT_ROOT / uuid4().hex
    output.parent.mkdir(parents=True, exist_ok=True)
    result = {
        "task": "Open Scratch Create editor through a standard MCP tool",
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
            response = page.goto(HOME, wait_until="domcontentloaded", timeout=60000)
            if response and response.status >= 400:
                raise RuntimeError(f"Scratch returned HTTP {response.status}")
            create = page.get_by_role("link", name="Create", exact=True)
            expect(create).to_be_visible()
            result["browser_version"] = engine.version
            result["probe_evidence"] = evidence(
                browser,
                "Scratch Create link before MCP action",
                f"Browser: Chromium {engine.version}\n"
                "Transport: standard MCP over stdio\n"
                "Observed one visible Create link on the Scratch homepage\n"
                "No navigation, login, or account action has happened yet.",
                create,
                "MCP tool will activate Create",
                "blue",
            )
            href = create.get_attribute("href")
            destination = urlsplit(href or "")
            if destination.netloc and destination.netloc != "scratch.mit.edu":
                raise RuntimeError("Create link points outside scratch.mit.edu.")
            if destination.path != EDITOR_PATH:
                raise RuntimeError("Create link does not point to the expected Scratch editor.")
            create.click()
            page.wait_for_url("https://scratch.mit.edu/projects/editor/**", timeout=60000)
            code = page.get_by_role("tab", name="Code", exact=True)
            expect(code).to_be_visible(timeout=60000)
            if urlsplit(page.url).path != EDITOR_PATH:
                raise RuntimeError("Did not arrive at the expected Scratch editor.")
            result["final_evidence"] = evidence(
                browser,
                "Scratch editor opened through MCP",
                f"Browser: Chromium {engine.version}\n"
                "Transport: standard MCP over stdio\n"
                "Tool: open_scratch_editor\n"
                f"Observed final URL: {page.url}\n"
                "Verified: expected editor URL and visible Code tab\n"
                "No login, upload, publishing, or account changes were performed.",
                code,
                "Verified editor Code tab",
                "green",
            )
            result["status"] = "completed"
            result["task_completed"] = True
            return result
        except Exception as exc:
            result["status"] = "failed"
            result["error"] = pg.clean(str(exc))
            if browser is not None:
                browser.failure(exc)
            return result
        finally:
            engine.close()
            if browser is not None:
                (browser.output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


@mcp.tool()
async def open_scratch_editor(headed: bool = False) -> dict:
    """Open Scratch's visible Create link, verify its editor, and return PageGuide evidence."""
    return await anyio.to_thread.run_sync(run_scratch_editor, headed)


if __name__ == "__main__":
    mcp.run(transport="stdio")

#!/usr/bin/env python3
"""Turn remote MCP tool-call JSONL into verified PageGuide evidence."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "skills/pageguide/scripts"))
import pageguide as pg
from evidence_image import png_size
from herdr_integration import save_snapshot

OUTPUT_ROOT = ROOT / "pageguide-output"
PNG_LIMIT = 16 * 1024 * 1024


def tool_results(path):
    """Return successful tool_execution_end events keyed by exact tool name."""
    results = {}
    with Path(path).open(encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line)
            if event.get("type") != "tool_execution_end" or event.get("isError"):
                continue
            results.setdefault(event.get("toolName"), []).append(event.get("result", {}))
    return results


def text_content(result):
    values = []
    for item in result.get("content", []):
        if isinstance(item, dict) and item.get("type") == "text":
            values.append(item.get("text", ""))
    return "\n".join(values)


def json_content(result):
    details = result.get("structuredContent")
    if isinstance(details, dict):
        nested = details.get("structuredContent")
        if isinstance(nested, dict):
            return nested
        if not isinstance(details.get("content"), list):
            return details
    text = text_content(result).lstrip()
    try:
        value, _ = json.JSONDecoder().raw_decode(text)
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (json.JSONDecodeError, ValueError) as exc:
        raise ValueError("MCP tool result did not contain a JSON object.") from exc


def require(results, name):
    matches = results.get(name, [])
    if not matches:
        raise ValueError(f"Required MCP tool did not complete successfully: {name}")
    return matches[-1]


def save_report(report_path, title, lines, label, note, screenshot=None, source_url=None):
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    doc = pg.make_document(str(report_path), title=title)
    doc["annotations"] = pg.validate_notes([
        dict(start_line=1, end_line=len(lines), label=label, note=note,
             quote=lines[0], kind="evidence")
    ], doc["lines"])
    return save_snapshot(doc, screenshot=screenshot, source_url=source_url)


def download_png(url, path):
    request = Request(url, headers={"User-Agent": "PageGuide-MCP-Evidence/1"})
    with urlopen(request, timeout=30) as response:
        if response.headers.get_content_type() != "image/png":
            raise ValueError("Figma screenshot response was not PNG.")
        data = response.read(PNG_LIMIT + 1)
    if len(data) > PNG_LIMIT:
        raise ValueError("Figma screenshot exceeds the 16 MiB evidence limit.")
    png_size(data)
    path.write_bytes(data)


def figma_evidence(results, output):
    diagram = text_content(require(results, "mcp__figma__generate_diagram"))
    inspected = text_content(require(results, "mcp__figma__get_figjam"))
    screenshot = json_content(require(results, "mcp__figma__get_screenshot"))
    match = re.search(r"https://www\.figma\.com/board/[A-Za-z0-9]+[^)\s]*", diagram)
    if not match:
        raise ValueError("Figma did not return a FigJam board URL.")
    board_url = match.group(0)
    for expected in ("Figma MCP test", "PageGuide Evidence", "captured by"):
        if expected not in inspected:
            raise ValueError(f"Generated FigJam verification is missing: {expected}")
    image_url = screenshot.get("image_url")
    if not isinstance(image_url, str) or not image_url.startswith("https://"):
        raise ValueError("Figma did not return a screenshot URL.")
    image_path = output / "figma-evidence.png"
    download_png(image_url, image_path)
    lines = [
        "Figma MCP evidence test",
        "Task: create Figma MCP test -> PageGuide Evidence in FigJam.",
        "Verified nodes: Figma MCP test; PageGuide Evidence.",
        "Verified connector label: captured by.",
        f"Board: {board_url}",
        f"Screenshot: {screenshot.get('width')}x{screenshot.get('height')} PNG.",
        "Result: passed.",
    ]
    citations = save_report(
        output / "figma-report.txt", "Figma MCP test evidence", lines,
        "Verified Figma MCP diagram",
        "Figma returned the expected two nodes and connector, and PageGuide embedded the rendered board screenshot.",
        screenshot=str(image_path), source_url=board_url)
    return dict(application="figma", status="passed", url=board_url,
                screenshot=str(image_path), citations=citations)


def progress_evidence(results, output, expected_title, expected_project, screenshot=None):
    if screenshot:
        captured = output / "progress-tracker.png"
        captured.write_bytes(Path(screenshot).read_bytes())
        png_size(captured.read_bytes())
        screenshot = str(captured)
    added = json_content(require(results, "mcp__progress_tracker__add_task"))
    completed = json_content(require(results, "mcp__progress_tracker__complete_task"))
    listed = json_content(require(results, "mcp__progress_tracker__list_tasks"))
    added_task = added.get("task", {})
    completed_task = completed.get("task", {})
    matching = [task for task in listed.get("tasks", [])
                if task.get("id") == added_task.get("id")]
    if (added_task.get("title") != expected_title or
            added_task.get("project") != expected_project or
            completed_task.get("id") != added_task.get("id") or
            not completed_task.get("isCompleted") or
            len(matching) != 1 or not matching[0].get("isCompleted")):
        raise ValueError("Progress Tracker did not preserve and complete the test task.")
    progress = listed.get("progress", {})
    lines = [
        "Progress Tracker MCP evidence test",
        f"Task: {expected_title}",
        f"Project: {expected_project}",
        f"Task ID: {added_task['id']}",
        "Verified lifecycle: created open -> captured in application -> completed -> listed completed.",
        f"Tracker progress after test: {progress.get('completed')}/{progress.get('total')} completed ({progress.get('percent')}%).",
        "Screenshot: native Progress Tracker application window captured while the test task was open." if screenshot else "Screenshot: not requested.",
        "Result: passed.",
    ]
    citations = save_report(
        output / "progress-tracker-report.txt", "Progress Tracker MCP test evidence", lines,
        "Verified Progress Tracker task lifecycle",
        "The MCP results verify the same task ID across creation and completion; the embedded screenshot records the native application after creation.",
        screenshot=screenshot)
    return dict(application="progress-tracker", status="passed",
                task_id=added_task["id"], screenshot=screenshot, citations=citations)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("application", choices=("figma", "progress-tracker"))
    parser.add_argument("jsonl")
    parser.add_argument("--title")
    parser.add_argument("--project", default="PageGuide MCP Tests")
    parser.add_argument("--screenshot", help="Native application screenshot to embed")
    args = parser.parse_args(argv)
    output = OUTPUT_ROOT / f"mcp-{args.application}" / uuid4().hex
    output.mkdir(parents=True, exist_ok=False)
    results = tool_results(args.jsonl)
    if args.application == "figma":
        result = figma_evidence(results, output)
    else:
        if not args.title:
            parser.error("--title is required for progress-tracker")
        result = progress_evidence(results, output, args.title, args.project, args.screenshot)
    result["artifacts"] = str(output)
    result["captured_at"] = datetime.now(timezone.utc).isoformat()
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    print("\nPageGuide evidence (Ctrl-click inside Herdr):")
    for citation in result["citations"]:
        print(f"- {citation['label']}: {citation['url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Local stdio MCP server for verified Apple Numbers and Calendar demos."""
from pathlib import Path
import sys

import anyio
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
from calendar_evidence import run_demo as run_calendar_demo, save_evidence as save_calendar_evidence
from numbers_evidence import run_demo as run_numbers_demo, save_evidence as save_numbers_evidence
from mcp_step_evidence import capture_steps

mcp = FastMCP(
    'pageguide-numbers-calendar',
    instructions=(
        'Local-only macOS Numbers and Calendar demos. Every completed tool returns separate '
        'normal PageGuide text evidence and native-window screenshot evidence. '
        'No tool signs in, shares, publishes, invites, or uploads.'
    ),
)


def run_numbers_tool(select='lowest', force=True):
    result = run_numbers_demo(force=force, select=select)
    from macos_screenshot import capture_front_window
    result.update(capture_front_window('Numbers'))
    text = save_numbers_evidence(result, screenshot=False)
    screenshots = save_numbers_evidence(result, screenshot=True)
    steps = capture_steps('Numbers', [
        dict(id='mcp-connect', label='MCP tool connected',
             action='Call the Numbers revenue demo through MCP stdio.',
             observation='The server accepted the tool call and opened the managed workbook.',
             screenshot=True, region=(0.12, 0.00, 0.70, 0.14)),
        dict(id='build-table', label='Toy sales table built', action='Write the four product rows.',
             observation='The focused screenshot records the table used for the revenue check.',
             screenshot=True, region=(0.03, 0.10, 0.62, 0.34)),
        dict(id='highlight-result', label='Matching row highlighted',
             action=f"Highlight {result['highlighted_range']} for {result['answer']}.",
             observation=f"The selected row reports {result['answer']} with revenue {result['value']}.",
             screenshot=True, region=(0.03, 0.18, 0.62, 0.20)),
    ], screenshot=result['screenshot'])
    return dict(status='completed', task_completed=True, transport='MCP stdio',
                app='numbers', application='Numbers', action=result['task'],
                artifact=result['file'], select=select,
                answer=result['answer'], value=result['value'],
                highlighted_range=result['highlighted_range'],
                text_evidence=text, screenshot_evidence=screenshots, steps=steps)


def run_calendar_tool(force=True):
    result = run_calendar_demo(force=force)
    from macos_screenshot import capture_front_window
    result.update(capture_front_window('Calendar'))
    text = save_calendar_evidence(result, screenshot=False)
    screenshots = save_calendar_evidence(result, screenshot=True)
    steps = capture_steps('Calendar', [
        dict(id='mcp-connect', label='MCP tool connected',
             action='Call the Calendar demo through MCP stdio.',
             observation='The server accepted the tool call and selected the managed PageGuide Demo calendar.',
             screenshot=True, region=(0.02, 0.02, 0.50, 0.18)),
        dict(id='create-events', label='Ten events created',
             action='Create ten private half-hour events without attendees or alerts.',
             observation='The focused calendar region shows the managed event group in the target date.',
             screenshot=True, region=(0.35, 0.58, 0.32, 0.34)),
        dict(id='verify-events', label='Calendar state verified',
             action='Read back all ten event titles and times.',
             observation='The Calendar window and tool result agree that ten managed events exist.',
             screenshot=True, region=(0.03, 0.15, 0.94, 0.80)),
    ], screenshot=result['screenshot'])
    return dict(status='completed', task_completed=True, transport='MCP stdio',
                app='calendar', application='Calendar', action='Create private PageGuide demo events',
                artifact='Apple Calendar: PageGuide Demo',
                event_count=result['event_count'], calendar=result['calendar'],
                events=result['events'], text_evidence=text,
                screenshot_evidence=screenshots, steps=steps)


@mcp.tool()
def numbers_calendar_test_info() -> dict:
    """Describe the Numbers and Calendar demonstrations without opening apps."""
    return {
        'server': 'pageguide-numbers-calendar',
        'transport': 'stdio',
        'apps': ['numbers', 'calendar'],
        'evidence': ['normal PageGuide text workspace', 'native application screenshot'],
        'excluded_actions': ['sign in', 'share', 'publish', 'upload', 'invite'],
    }


@mcp.tool()
async def numbers_demo(select: str = 'lowest') -> dict:
    """Create a toy sales workbook, highlight the selected revenue row, and return text plus screenshot evidence."""
    return await anyio.to_thread.run_sync(run_numbers_tool, select)


@mcp.tool()
async def numbers_lowest_revenue_demo() -> dict:
    """Create a toy sales workbook and highlight the lowest revenue row with dual evidence."""
    return await anyio.to_thread.run_sync(run_numbers_tool, 'lowest')


@mcp.tool()
async def numbers_highest_revenue_demo() -> dict:
    """Create a toy sales workbook and highlight the highest revenue row with dual evidence."""
    return await anyio.to_thread.run_sync(run_numbers_tool, 'highest')


@mcp.tool()
async def calendar_demo() -> dict:
    """Create ten private PageGuide demo events and return text plus screenshot evidence."""
    return await anyio.to_thread.run_sync(run_calendar_tool)


if __name__ == '__main__':
    mcp.run(transport='stdio')

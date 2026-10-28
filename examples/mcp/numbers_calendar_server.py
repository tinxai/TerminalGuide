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
    return dict(status='completed', task_completed=True, transport='MCP stdio',
                app='numbers', application='Numbers', action=result['task'],
                artifact=result['file'], select=select,
                answer=result['answer'], value=result['value'],
                highlighted_range=result['highlighted_range'],
                text_evidence=text, screenshot_evidence=screenshots)


def run_calendar_tool(force=True):
    result = run_calendar_demo(force=force)
    from macos_screenshot import capture_front_window
    result.update(capture_front_window('Calendar'))
    text = save_calendar_evidence(result, screenshot=False)
    screenshots = save_calendar_evidence(result, screenshot=True)
    return dict(status='completed', task_completed=True, transport='MCP stdio',
                app='calendar', application='Calendar', action='Create private PageGuide demo events',
                artifact='Apple Calendar: PageGuide Demo',
                event_count=result['event_count'], calendar=result['calendar'],
                events=result['events'], text_evidence=text,
                screenshot_evidence=screenshots)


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

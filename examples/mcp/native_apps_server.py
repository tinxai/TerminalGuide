#!/usr/bin/env python3
"""Local stdio MCP server for verified native macOS application demos."""
from pathlib import Path
import sys

import anyio
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
from native_app_evidence import APP_CONFIG, run_demo_trajectory, save_evidence

mcp = FastMCP(
    'pageguide-native-apps',
    instructions=(
        'Local-only macOS application demos. Every completed tool returns separate '
        'normal PageGuide text evidence and native-window screenshot evidence. '
        'No tool signs in, shares, publishes, invites, or uploads.'
    ),
)


def run_tool(app, allow_private_window=False):
    result = run_demo_trajectory(app, allow_private_window=allow_private_window)
    text = save_evidence(result, screenshot=False)
    screenshots = save_evidence(result, screenshot=True)
    steps = result['steps']
    return dict(status='completed', task_completed=True, transport='MCP stdio',
                app=app, application=result['application'], action=result['action'],
                artifact=result['artifact'], text_evidence=text,
                screenshot_evidence=screenshots, steps=steps,
                trajectory=result['trajectory'],
                evidence_views=result['evidence_views'])


@mcp.tool()
def native_apps_test_info() -> dict:
    """Describe the supported local native-app demonstrations without opening an app."""
    return {
        'server': 'pageguide-native-apps',
        'transport': 'stdio',
        'apps': list(APP_CONFIG),
        'evidence': ['normal PageGuide text workspace', 'native application screenshot'],
        'excluded_actions': ['sign in', 'share', 'publish', 'upload', 'invite'],
    }


@mcp.tool()
async def voice_memos_demo(allow_private_window: bool = False) -> dict:
    """Open Voice Memos without recording and return text plus screenshot evidence.

    The window may display existing memo names, so screenshot capture requires
    allow_private_window=true.
    """
    return await anyio.to_thread.run_sync(run_tool, 'voice-memos', allow_private_window)


@mcp.tool()
async def capcut_demo(allow_private_window: bool = False) -> dict:
    """Open CapCut without importing or publishing and return dual evidence.

    The startup window may display existing project names, so screenshot capture
    requires allow_private_window=true.
    """
    return await anyio.to_thread.run_sync(run_tool, 'capcut', allow_private_window)


@mcp.tool()
async def stickies_demo() -> dict:
    """Create a local-only PageGuide Stickies note and return dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'stickies', False)


@mcp.tool()
async def quicktime_demo() -> dict:
    """Generate and open a one-second local test tone and return dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'quicktime', False)


@mcp.tool()
async def quicktime_player_demo() -> dict:
    """Generate and open a one-second local test tone and return dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'quicktime', False)


@mcp.tool()
async def weather_demo() -> dict:
    """Search Weather for fixed demo city San Francisco and return dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'weather', False)


@mcp.tool()
async def notes_demo() -> dict:
    """Create a local-only PageGuide Notes note and return dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'notes', False)


@mcp.tool()
async def note_demo() -> dict:
    """Create a local-only PageGuide Notes note and return dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'notes', False)


@mcp.tool()
async def chess_demo() -> dict:
    """Launch Chess.app locally for a safe toy task and return dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'chess', False)


@mcp.tool()
async def voice_memo_demo(allow_private_window: bool = False) -> dict:
    """Open Voice Memos without recording and return text plus screenshot evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'voice-memos', allow_private_window)


if __name__ == '__main__':
    mcp.run(transport='stdio')

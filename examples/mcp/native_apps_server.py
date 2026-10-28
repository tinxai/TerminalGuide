#!/usr/bin/env python3
"""Local stdio MCP server for verified native macOS application demos."""
from pathlib import Path
import sys

import anyio
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
from native_app_evidence import APP_CONFIG, run_demo, save_evidence
from mcp_step_evidence import capture_steps

mcp = FastMCP(
    'pageguide-native-apps',
    instructions=(
        'Local-only macOS application demos. Every completed tool returns separate '
        'normal PageGuide text evidence and native-window screenshot evidence. '
        'No tool signs in, shares, publishes, invites, or uploads.'
    ),
)


CONTROL_REGIONS = {
    'voice-memos': (0.10, 0.78, 0.18, 0.20),
    'capcut': (0.14, 0.02, 0.64, 0.22),
    'stickies': (0.00, 0.00, 0.90, 0.38),
    'quicktime': (0.18, 0.12, 0.70, 0.72),
    'weather': (0.02, 0.04, 0.30, 0.38),
    'notes': (0.04, 0.04, 0.75, 0.40),
    'chess': (0.15, 0.15, 0.70, 0.70),
}


def run_tool(app, allow_private_window=False):
    result = run_demo(app, screenshot=True, allow_private_window=allow_private_window)
    text = save_evidence(result, screenshot=False)
    screenshots = save_evidence(result, screenshot=True)
    canonical = 'quicktime' if app == 'quicktimeplayer' else app
    steps = capture_steps(result['application'], [
        dict(id='mcp-connect', label='MCP tool connected',
             action=f'Call the {canonical} demo through MCP stdio.',
             observation='The server accepted the tool call and selected the requested local application.',
             screenshot=True, region=(0.01, 0.00, 0.70, 0.16)),
        dict(id='target-control', label='Relevant app control', action=result['action'],
             observation='The focused crop records the button, control, or content directly related to this step.',
             screenshot=True, region=CONTROL_REGIONS.get(canonical, (0.05, 0.05, 0.90, 0.60))),
        dict(id='verified-result', label='Verified application state', action='Inspect the resulting native window.',
             observation='The native window was captured after the toy task without sharing or publishing.',
             screenshot=True, region=(0.03, 0.12, 0.94, 0.82)),
    ], screenshot=result['screenshot'])
    return dict(status='completed', task_completed=True, transport='MCP stdio',
                app=app, application=result['application'], action=result['action'],
                artifact=result['artifact'], text_evidence=text,
                screenshot_evidence=screenshots, steps=steps)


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

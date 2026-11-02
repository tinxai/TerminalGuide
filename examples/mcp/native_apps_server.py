#!/usr/bin/env python3
"""Local stdio MCP server for verified native macOS application demos."""
from pathlib import Path
import sys

import anyio
from mcp.server.fastmcp import FastMCP

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
from native_app_evidence import APP_CONFIG, run_demo_trajectory, save_evidence
from mcp_step_evidence import run_live_arrow_guide

mcp = FastMCP(
    'pageguide-native-apps',
    instructions=(
        'Local-only macOS application demos. Every completed tool returns separate '
        'normal PageGuide text evidence and native-window screenshot evidence. '
        'No tool signs in, shares, publishes, invites, or uploads.'
    ),
)


def run_live_tool(application, steps, duration=300, window=''):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 64:
        raise ValueError('Live arrow guide requires 1–64 ordered steps.')
    normalized = []
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            raise ValueError('Every live arrow step must be an object.')
        item = dict(step)
        item.setdefault('id', f'live-step-{index}')
        item.setdefault('label', f'Step {index}')
        target = dict(item.get('target') or {})
        target.setdefault('application', application)
        if window:
            target.setdefault('window', window)
        item['target'] = target
        normalized.append(item)
    return run_live_arrow_guide(normalized, duration=duration)


def run_tool(app, allow_private_window=False, guide_path='auto'):
    result = run_demo_trajectory(app, allow_private_window=allow_private_window,
                                 guide_path=guide_path)
    text = save_evidence(result, screenshot=False)
    screenshots = save_evidence(result, screenshot=True)
    steps = result['steps']
    return dict(status=result['status'], task_completed=result['task_completed'],
                guide_path=guide_path, transport='MCP stdio',
                app=app, application=result['application'], action=result['action'],
                artifact=result['artifact'], text_evidence=text,
                screenshot_evidence=screenshots, steps=steps,
                trajectory=result['trajectory'],
                evidence_views=result['evidence_views'],
                bundle_evidence=result.get('bundle_evidence', []))


@mcp.tool()
async def live_arrow_guide(application: str, steps: list[dict], duration: int = 300,
                           window: str = '') -> dict:
    """Focus one file and show ordered arrows that advance after each target click."""
    return await anyio.to_thread.run_sync(
        run_live_tool, application, steps, duration, window)


@mcp.tool()
def native_apps_test_info() -> dict:
    """Describe the supported local native-app demonstrations without opening an app."""
    return {
        'server': 'pageguide-native-apps',
        'transport': 'stdio',
        'apps': list(APP_CONFIG),
        'evidence': ['normal PageGuide text workspace', 'native application screenshot'],
        'guide_modes': ['manual checkpointed bundle', 'auto', 'live click-to-advance arrows'],
        'excluded_actions': ['sign in', 'share', 'publish', 'upload', 'invite'],
    }


@mcp.tool()
async def voice_memos_demo(allow_private_window: bool = False,
                           guide_path: str = 'auto') -> dict:
    """Open Voice Memos in manual or automatic evidence mode without recording."""
    return await anyio.to_thread.run_sync(
        run_tool, 'voice-memos', allow_private_window, guide_path)


@mcp.tool()
async def capcut_demo(allow_private_window: bool = False,
                      guide_path: str = 'auto') -> dict:
    """Open CapCut in manual or automatic evidence mode without publishing."""
    return await anyio.to_thread.run_sync(
        run_tool, 'capcut', allow_private_window, guide_path)


@mcp.tool()
async def stickies_demo(guide_path: str = 'auto') -> dict:
    """Prepare or create a local PageGuide Sticky with dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'stickies', False, guide_path)


@mcp.tool()
async def quicktime_demo(guide_path: str = 'auto') -> dict:
    """Prepare or open a one-second local test tone with dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'quicktime', False, guide_path)


@mcp.tool()
async def quicktime_player_demo(guide_path: str = 'auto') -> dict:
    """Prepare or open a one-second local test tone with dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'quicktime', False, guide_path)


@mcp.tool()
async def weather_demo(guide_path: str = 'auto') -> dict:
    """Prepare or perform the fixed San Francisco Weather search with evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'weather', False, guide_path)


@mcp.tool()
async def notes_demo(guide_path: str = 'auto') -> dict:
    """Prepare or create a local PageGuide Notes note with dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'notes', False, guide_path)


@mcp.tool()
async def note_demo(guide_path: str = 'auto') -> dict:
    """Prepare or create a local PageGuide Notes note with dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'notes', False, guide_path)


@mcp.tool()
async def chess_demo(guide_path: str = 'auto') -> dict:
    """Prepare or launch Chess.app for a safe toy task with dual evidence."""
    return await anyio.to_thread.run_sync(run_tool, 'chess', False, guide_path)


@mcp.tool()
async def voice_memo_demo(allow_private_window: bool = False,
                          guide_path: str = 'auto') -> dict:
    """Open Voice Memos in manual or automatic evidence mode without recording."""
    return await anyio.to_thread.run_sync(
        run_tool, 'voice-memos', allow_private_window, guide_path)


if __name__ == '__main__':
    mcp.run(transport='stdio')

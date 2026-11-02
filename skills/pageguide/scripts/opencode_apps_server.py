#!/usr/bin/env python3
"""Local MCP tools for PageGuide arrows in three allowlisted macOS apps."""
import shutil
import subprocess

import anyio
from mcp.server.fastmcp import FastMCP

from mcp_step_evidence import run_live_arrow_guide


APPS = {
    'numbers': 'Numbers',
    'weather': 'Weather',
    'stickies': 'Stickies',
}


def application_name(value):
    key = str(value or '').strip().lower()
    if key not in APPS:
        raise ValueError('Supported applications are Numbers, Weather, and Stickies.')
    return APPS[key]


def app_is_installed(application):
    result = subprocess.run(['open', '-Ra', application], capture_output=True, text=True)
    return result.returncode == 0


def app_is_running(application):
    return subprocess.run(['pgrep', '-x', application], capture_output=True).returncode == 0


def open_application(application):
    subprocess.run(['open', '-a', application], check=True, capture_output=True)
    return {'application': application, 'opened': True,
            'message': f'{application} is ready for target probing.'}


def arrow_status():
    executable = shutil.which('bigarrow')
    if not executable:
        return {'installed': False, 'executable': None,
                'message': 'Install bigarrow 0.5.1 or newer.'}
    result = subprocess.run([executable, 'doctor'], capture_output=True, text=True)
    output = (result.stdout or result.stderr or '').strip()
    return {'installed': True, 'executable': executable, 'doctor': output,
            'ready': result.returncode == 0 and 'accessibility:    granted' in output}


def normalize_steps(application, steps, window=''):
    if not isinstance(steps, list) or not 1 <= len(steps) <= 32:
        raise ValueError('Live arrow guides require 1–32 ordered steps.')
    normalized = []
    for index, step in enumerate(steps, 1):
        if not isinstance(step, dict):
            raise ValueError('Every live arrow step must be an object.')
        item = dict(step)
        item.setdefault('id', f'live-step-{index}')
        item.setdefault('label', f'Step {index}')
        target = dict(item.get('target') or {})
        target['application'] = application
        if window:
            target.setdefault('window', window)
        item['target'] = target
        normalized.append(item)
    return normalized


def probe_target(application, name, role='', window=''):
    executable = shutil.which('bigarrow')
    if not executable:
        raise ValueError('bigarrow 0.5.1 or newer is required.')
    app_target = application + (f':{window}' if window else '')
    command = [executable, 'point', '--element', name, '--app', app_target,
               '--text', 'PageGuide target check', '--dry-run', '--json']
    if role:
        command[6:6] = ['--role', role]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout).strip() or
                         f'Could not resolve {name!r} in {app_target}.')
    return {'resolved': True, 'application': application, 'window': window,
            'name': name, 'role': role or None, 'result': result.stdout.strip()}


mcp = FastMCP(
    'pageguide-apps',
    instructions=(
        'Local-only live PageGuide arrows for Numbers, Weather, and Stickies. '
        'Call app_arrow_status first and open_supported_app when the requested app is not '
        'running. Use probe_app_target to verify accessible names, then live_arrow_guide '
        'for an ordered click-to-advance walkthrough. Never invent screen bounds or claim '
        'that an unresolved target was highlighted.'
    ),
)


@mcp.tool()
def app_arrow_status() -> dict:
    """Check the three allowlisted apps, bigarrow, and Accessibility readiness."""
    return {
        'applications': {
            name: {'application': application, 'installed': app_is_installed(application),
                   'running': app_is_running(application)}
            for name, application in APPS.items()
        },
        'bigarrow': arrow_status(),
    }


@mcp.tool()
def open_supported_app(application: str) -> dict:
    """Open one allowlisted app so its accessible controls can be resolved."""
    return open_application(application_name(application))


@mcp.tool()
def probe_app_target(application: str, name: str, role: str = '', window: str = '') -> dict:
    """Verify an accessible UI-element name without drawing or clicking anything."""
    app = application_name(application)
    return probe_target(app, name, role=role, window=window)


@mcp.tool()
async def live_arrow_guide(application: str, steps: list[dict], duration: int = 300,
                           window: str = '') -> dict:
    """Show ordered arrows that advance only when the user clicks each target."""
    app = application_name(application)
    normalized = normalize_steps(app, steps, window=window)
    return await anyio.to_thread.run_sync(
        run_live_arrow_guide, normalized, 'bigarrow', duration)


if __name__ == '__main__':
    mcp.run(transport='stdio')

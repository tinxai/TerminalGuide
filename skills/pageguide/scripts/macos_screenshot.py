"""Capture a macOS application's front window as immutable PNG evidence."""
from pathlib import Path
import platform
import re
import subprocess
import time
from uuid import uuid4

from evidence_image import png_size

APP_NAME = re.compile(r'^[A-Za-z0-9 ._-]{1,80}$')


def capture_path(application):
    slug = re.sub(r'[^a-z0-9]+', '-', application.lower()).strip('-') or 'app'
    root = Path.home() / '.local/state/pageguide/app-captures'
    root.mkdir(parents=True, exist_ok=True)
    return root / f'{slug}-{uuid4().hex}.png'


def swift_window_tool(*arguments):
    tool = Path(__file__).with_name('macos_window_id.swift')
    return subprocess.run(['swift', str(tool), *arguments], capture_output=True, text=True)


def require_capture_access():
    result = swift_window_tool('--check')
    if result.returncode or result.stdout.strip() != 'available':
        raise ValueError('macOS Screen Recording permission is required for screenshot evidence.')


def front_window_id(application, owner=None):
    if not APP_NAME.fullmatch(application) or not APP_NAME.fullmatch(owner or application):
        raise ValueError('Application name contains unsupported characters.')
    script = f'tell application "{application}" to id of front window'
    result = subprocess.run(['osascript', '-e', script], capture_output=True, text=True)
    value = result.stdout.strip()
    if not result.returncode and value.isdigit():
        return int(value)
    # Non-scriptable MCP applications still appear in CoreGraphics. The Swift
    # fallback avoids a PyObjC dependency and can capture obscured windows.
    result = swift_window_tool(owner or application)
    value = result.stdout.strip()
    if result.returncode or not value.isdigit():
        raise ValueError((result.stderr or result.stdout).strip() or
                         f'{application} does not have a capturable front window.')
    return int(value)


def capture_front_window(application, output=None, wait=0.5, owner=None):
    """Capture the exact application window, even when another app overlaps it."""
    if platform.system() != 'Darwin':
        raise ValueError('Application screenshots require macOS.')
    require_capture_access()
    output = Path(output or capture_path(application)).expanduser().resolve()
    if output.suffix.lower() != '.png':
        raise ValueError('Screenshot output must use the .png extension.')
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['open', '-a', application], check=True, capture_output=True)
    if wait:
        time.sleep(wait)
    window_id = front_window_id(application, owner=owner)
    result = subprocess.run(['screencapture', '-x', '-l', str(window_id), str(output)],
                            capture_output=True, text=True)
    if result.returncode or not output.is_file():
        raise ValueError(result.stderr.strip() or f'Could not capture the {application} window.')
    data = output.read_bytes()
    png_size(data)
    return dict(application=application, window_id=window_id, screenshot=str(output))

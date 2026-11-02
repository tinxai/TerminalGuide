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


def visible_window_bounds(application, owner=None):
    owner = owner or application
    if not APP_NAME.fullmatch(application) or not APP_NAME.fullmatch(owner):
        raise ValueError('Application name contains unsupported characters.')
    source = f'''tell application "{application}" to activate
delay 0.5
tell application "System Events"
  tell process "{owner}"
    set frontmost to true
    try
      perform action "AXRaise" of front window
    end try
    set p to position of front window
    set s to size of front window
    return (item 1 of p as text) & "," & (item 2 of p as text) & "," & (item 1 of s as text) & "," & (item 2 of s as text)
  end tell
end tell'''
    result = subprocess.run(['osascript', '-e', source], capture_output=True, text=True)
    try:
        values = [int(value.strip()) for value in result.stdout.strip().split(',')]
    except ValueError:
        values = []
    if result.returncode or len(values) != 4 or min(values[2:]) <= 0:
        raise ValueError((result.stderr or result.stdout).strip() or
                         f'Could not locate the visible {owner} window.')
    return values


def frontmost_process():
    source = 'tell application "System Events" to name of first process whose frontmost is true'
    result = subprocess.run(['osascript', '-e', source], capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ''


def set_process_visible(name, visible):
    if not APP_NAME.fullmatch(name):
        return False
    value = 'true' if visible else 'false'
    source = f'tell application "System Events" to set visible of process "{name}" to {value}'
    return subprocess.run(['osascript', '-e', source], capture_output=True).returncode == 0


def reveal_for_screen_capture(owner):
    """Momentarily hide overlapping apps until the requested window is visible."""
    hidden = []
    for _ in range(8):
        current = frontmost_process()
        if not current or current == owner:
            break
        if current in ('Finder', 'Dock', 'SystemUIServer') or not set_process_visible(current, False):
            break
        hidden.append(current)
        time.sleep(0.15)
    return hidden


def capture_front_window(application, output=None, wait=0.5, owner=None, screen_crop=False):
    """Capture a native window by ID, or crop its visible screen pixels."""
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
    hidden = []
    try:
        if screen_crop:
            x, y, width, height = visible_window_bounds(application, owner=owner)
            hidden = reveal_for_screen_capture(owner or application)
            time.sleep(0.5)
            command = ['screencapture', '-x', f'-R{x},{y},{width},{height}', str(output)]
        else:
            command = ['screencapture', '-x', '-l', str(window_id), str(output)]
        result = subprocess.run(command, capture_output=True, text=True)
    finally:
        for process in reversed(hidden):
            set_process_visible(process, True)
    if result.returncode or not output.is_file():
        raise ValueError(result.stderr.strip() or f'Could not capture the {application} window.')
    data = output.read_bytes()
    png_size(data)
    return dict(application=application, window_id=window_id, screenshot=str(output))

"""Add or remove the PageGuide click handler in the user's WezTerm config, safely."""
from datetime import datetime
import os
from pathlib import Path
import re

HANDLER = Path(__file__).resolve().parent.parent / 'wezterm' / 'pageguide.lua'
BEGIN = '-- >>> PageGuide: Shift-click evidence links (pg setup --wezterm) >>>'
END = '-- <<< PageGuide <<<'
RETURN = re.compile(r'(?m)^[ \t]*return[ \t]+config[ \t]*(?:--.*)?$')
STARTER = "local wezterm = require 'wezterm'\nlocal config = wezterm.config_builder()\n\n"


def config_path(home=None):
    """The config WezTerm reads: ~/.wezterm.lua, else ~/.config/wezterm/wezterm.lua, else a new ~/.wezterm.lua."""
    home = Path(home) if home else Path.home()
    for candidate in (home / '.wezterm.lua', home / '.config/wezterm/wezterm.lua'):
        if candidate.exists():
            return candidate
    return home / '.wezterm.lua'


def block():
    body = HANDLER.read_text(encoding='utf-8').rstrip('\n')
    return f'{BEGIN}\n{body}\n{END}\n'


def backup(path):
    """Copy the config beside itself; an earlier backup is never overwritten."""
    stem = path.name + '.bak-pageguide'
    target, number = path.with_name(stem), 1
    while target.exists():
        number += 1
        target = path.with_name(f'{stem}-{number}')
    target.write_bytes(path.read_bytes())
    return target


def write(path, text):
    """Replace the file in one step; a symlinked config (dotfiles) is written through."""
    real = Path(os.path.realpath(path))
    temp = real.with_name(real.name + '.pageguide-tmp')
    temp.write_text(text, encoding='utf-8')
    if real.exists():
        os.chmod(temp, real.stat().st_mode & 0o777)
    os.replace(temp, real)


def install(path=None):
    """Returns (status, path, backup): created, added, updated or present."""
    path = Path(path) if path else config_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        write(path, STARTER + block() + '\nreturn config\n')
        return 'created', path, None
    text = path.read_text(encoding='utf-8')
    if BEGIN in text:
        start = text.index(BEGIN)
        stop = text.index(END, start) + len(END)
        replacement = block().rstrip('\n')
        if text[start:stop] == replacement:
            return 'present', path, None
        saved = backup(path)
        write(path, text[:start] + replacement + text[stop:])
        return 'updated', path, saved
    if 'pageguide%.invalid/evidence' in text:
        return 'present', path, None
    matches = list(RETURN.finditer(text))
    if not matches:
        raise ValueError(f'{path} has no "return config" line, so PageGuide cannot tell where to add the '
                         f'handler. Paste {HANDLER} into it by hand, above your final return.')
    at = matches[-1].start()
    saved = backup(path)
    write(path, text[:at] + block() + '\n' + text[at:])
    return 'added', path, saved


def remove(path=None):
    """Returns (status, path): 'removed' or 'absent'. Handlers pasted by hand are left alone."""
    path = Path(path) if path else config_path()
    if not path.exists():
        return 'absent', path
    text = path.read_text(encoding='utf-8')
    if BEGIN not in text:
        if 'pageguide%.invalid/evidence' in text:
            raise ValueError(f'The handler in {path} was added by hand; delete it yourself.')
        return 'absent', path
    start, stop = text.index(BEGIN), text.index(END, text.index(BEGIN)) + len(END)
    stop += 1 if text[stop:stop + 1] == '\n' else 0
    stop += 1 if text[stop:stop + 1] == '\n' else 0  # the blank line install() added after the block
    backup(path)
    write(path, text[:start] + text[stop:])
    return 'removed', path

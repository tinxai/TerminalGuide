#!/usr/bin/env python3
"""Local evidence snapshots and a Herdr terminal overlay (Python standard library)."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import uuid

# The reserved .invalid hostname is a local routing marker, never a web service.
URL_RE = re.compile(r'https://pageguide\.invalid/evidence/([0-9a-f]{32})/([1-9][0-9]{0,5})\Z')
PLUGIN_ID = 'pageguide.evidence'
MAX_SNAPSHOT_BYTES = 80 * 1024 * 1024


def storage_dir():
    base = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state')
    if not base.is_absolute():
        raise ValueError('XDG_STATE_HOME must be an absolute path.')
    return base / 'pageguide' / 'evidence'


def parse_url(url):
    match = URL_RE.fullmatch(url)
    if not match:
        raise ValueError('Not a PageGuide evidence citation.')
    return match.group(1), int(match.group(2)) - 1


def save_snapshot(doc):
    if not doc['annotations']:
        raise ValueError('Citations require at least one annotation.')
    root = storage_dir()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    identifier = uuid.uuid4().hex
    snapshot = dict(doc, version=1, captured_at=datetime.now(timezone.utc).isoformat())
    if doc['path'] != '-':
        snapshot['path'] = str(Path(doc['path']).resolve())
    data = json.dumps(snapshot, ensure_ascii=True).encode('utf-8')
    if len(data) > MAX_SNAPSHOT_BYTES:
        raise ValueError('Snapshot exceeds 80 MiB; select a smaller source excerpt.')
    path = root / (identifier + '.json')
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)
    return [dict(number=i + 1, label=note['label'], start_line=note['start_line'],
                 end_line=note['end_line'], url=f'https://pageguide.invalid/evidence/{identifier}/{i + 1}')
            for i, note in enumerate(doc['annotations'])]


def load_snapshot(url):
    import pageguide as pg
    identifier, index = parse_url(url)
    path = storage_dir() / (identifier + '.json')
    if path.is_symlink():
        raise ValueError('Snapshot must not be a symbolic link.')
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_SNAPSHOT_BYTES + 1)
    except FileNotFoundError:
        raise ValueError('Evidence snapshot is missing on this machine. Regenerate the citations here.') from None
    if len(raw) > MAX_SNAPSHOT_BYTES:
        raise ValueError('Snapshot exceeds 80 MiB.')
    doc = json.loads(raw)
    if not isinstance(doc, dict) or doc.get('version') != 1:
        raise ValueError('Unsupported evidence snapshot format.')
    for key in ('source', 'path', 'title', 'captured_at', 'sha256'):
        if not isinstance(doc.get(key), str):
            raise ValueError(f'Invalid snapshot field: {key}.')
    if hashlib.sha256(doc['source'].encode()).hexdigest() != doc['sha256']:
        raise ValueError('Snapshot hash does not match its source text.')
    if pg.clean(doc['source']) != doc['source']:
        raise ValueError('Snapshot contains terminal control characters.')
    doc['lines'] = pg.source_lines(doc['source'])
    doc['annotations'] = pg.validate_notes(doc.get('annotations'), doc['lines'])
    if not 0 <= index < len(doc['annotations']):
        raise ValueError('Citation number is outside the snapshot.')
    for key in ('path', 'title', 'captured_at'):
        doc[key] = pg.clean(doc[key])
    return doc, index


def open_overlay(url, target_pane=None, context=None):
    # Validate before asking the host to launch anything. No URL is fetched.
    load_snapshot(url)
    if os.environ.get('HERDR_ENV') != '1':
        raise ValueError('Run this command inside Herdr, or use show --plain to read the snapshot.')
    context = context or {}
    target = target_pane or context.get('focused_pane_id')
    if not target:
        raise ValueError('No citation pane context. Supply --target-pane with the intended pane ID.')
    herdr = os.environ.get('HERDR_BIN_PATH', 'herdr')
    state = subprocess.run([herdr, 'pane', 'get', target], capture_output=True, text=True)
    if state.returncode:
        raise ValueError(state.stderr.strip() or 'Cannot locate the citation pane.')
    pane = json.loads(state.stdout).get('result', {}).get('pane', {})
    if not pane.get('focused'):
        raise ValueError('Focus the citation pane first; Herdr overlays open over the active pane.')
    # Herdr rejects explicit target/workspace parameters for overlays. Verify
    # the intended active pane above, then use the host's overlay placement.
    command = [herdr, 'plugin', 'pane', 'open',
               '--plugin', PLUGIN_ID, '--entrypoint', 'evidence', '--placement', 'overlay',
               '--env', 'PAGEGUIDE_CITATION=' + url,
               '--env', 'XDG_STATE_HOME=' + str(storage_dir().parents[1]), '--focus']
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or result.stdout.strip() or 'Herdr could not open the evidence overlay.')
    print(result.stdout.strip())


def handle_link():
    context = json.loads(os.environ.get('HERDR_PLUGIN_CONTEXT_JSON', '{}'))
    if not isinstance(context, dict):
        raise ValueError('Invalid Herdr link context.')
    url = context.get('clicked_url') or os.environ.get('HERDR_PLUGIN_CLICKED_URL', '')
    # Action commands receive the pane that originated the click through
    # HERDR_PANE_ID. Prefer that fresh host context over focused_pane_id, which
    # can describe the pane focused before the modified click was processed.
    clicked_pane = context.get('pane_id') or os.environ.get('HERDR_PANE_ID')
    open_overlay(url, target_pane=clicked_pane, context=context)


def plain_excerpt(doc, index):
    a = doc['annotations'][index]
    first, last = max(1, a['start_line'] - 2), min(len(doc['lines']), a['end_line'] + 2)
    result = [f"[{index + 1}] {a['label']}", f"{doc['path']} : L{a['start_line']}-{a['end_line']}",
              f"Saved {doc['captured_at']} | SHA256 {doc['sha256'][:12]}", a['note'], '']
    result += [f"{'>' if a['start_line'] <= n <= a['end_line'] else ' '} {n:>5} | {doc['lines'][n - 1]}"
               for n in range(first, last + 1)]
    return '\n'.join(result)


def view_terminal(doc, index):
    import curses
    import termios
    import tty
    input_fd = sys.stdin.fileno()
    input_mode = termios.tcgetattr(input_fd)
    def run(screen):
        nonlocal index
        # Some PTY launchers do not provide a controlling TTY, so curses can
        # leave stdin in canonical mode. Ensure single-key commands are read.
        tty.setcbreak(input_fd)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        screen.keypad(True)
        top, left, query, status = max(0, doc['annotations'][index]['start_line'] - 3), 0, '', ''
        def put(y, x, text, attr=0):
            h, w = screen.getmaxyx()
            if 0 <= y < h and 0 <= x < w - 1:
                try:
                    screen.addnstr(y, x, text, w - x - 1, attr)
                except curses.error:
                    pass
        while True:
            screen.erase()
            h, w = screen.getmaxyx()
            if h < 9 or w < 30:
                put(0, 0, 'Resize for evidence; q to close')
                screen.refresh()
                if screen.getch() in (ord('q'), 27):
                    return
                continue
            a = doc['annotations'][index]
            put(0, 0, f"PAGEGUIDE  [{index + 1}/{len(doc['annotations'])}] {a['label']}", curses.A_BOLD)
            put(1, 0, f"{doc['path']}  L{a['start_line']}-{a['end_line']}")
            put(2, 0, f"Saved {doc['captured_at']}  |  snapshot {doc['sha256'][:12]}", curses.A_DIM)
            note_lines = textwrap.wrap(a['note'], max(1, w - 2)) or ['']
            note_limit = min(6, max(1, h // 4))
            for i, line in enumerate(note_lines[:note_limit]):
                if i == note_limit - 1 and len(note_lines) > note_limit:
                    line = line[:max(1, w - 6)] + ' ...'
                put(3 + i, 0, line)
            start_row = 4 + min(note_limit, len(note_lines))
            visible = max(1, h - start_row - 2)
            top = min(max(0, top), max(0, len(doc['lines']) - visible))
            for y, n in enumerate(range(top, min(len(doc['lines']), top + visible)), start_row):
                cited = a['start_line'] <= n + 1 <= a['end_line']
                prefix = f"{'>' if cited else ' '} {n + 1:>5} | "
                text = doc['lines'][n].expandtabs(4)[left:]
                put(y, 0, prefix + text, curses.A_BOLD if cited else curses.A_NORMAL)
                if query:
                    pos = text.lower().find(query.lower())
                    if pos >= 0:
                        put(y, len(prefix) + pos, text[pos:pos + len(query)], curses.A_REVERSE)
            put(h - 2, 0, status or 'Saved evidence; > marks cited lines. Source file is not re-read.', curses.A_DIM)
            put(h - 1, 0, 'q/Esc close | arrows scroll | n/p citation | e evidence | / find', curses.A_REVERSE)
            screen.refresh()
            key = screen.getch()
            status = ''
            if key in (ord('q'), 27):
                return
            if key in (curses.KEY_DOWN, ord('j')): top += 1
            elif key in (curses.KEY_UP, ord('k')): top -= 1
            elif key in (curses.KEY_NPAGE, ord(' ')): top += visible
            elif key == curses.KEY_PPAGE: top -= visible
            elif key == curses.KEY_RIGHT: left += 8
            elif key == curses.KEY_LEFT: left = max(0, left - 8)
            elif key in (ord('n'), ord('p')):
                index = (index + (1 if key == ord('n') else -1)) % len(doc['annotations'])
                top, left = max(0, doc['annotations'][index]['start_line'] - 3), 0
            elif key == ord('e'):
                top, left = max(0, a['start_line'] - 3), 0
            elif key == ord('/'):
                value = ''
                while True:
                    screen.move(h - 2, 0); screen.clrtoeol(); put(h - 2, 0, 'Find: ' + value); screen.refresh()
                    char = screen.get_wch()
                    if char in ('\n', '\r', curses.KEY_ENTER): break
                    if char == '\x1b': value = ''; break
                    if char in (curses.KEY_BACKSPACE, '\x7f', '\b'): value = value[:-1]
                    elif isinstance(char, str) and char.isprintable() and len(value) < 200: value += char
                query = value
                matches = [i for i, line in enumerate(doc['lines']) if query and query.lower() in line.lower()]
                if matches: top, left = matches[0], 0
                status = f'{len(matches)} matching lines' if query else 'Search cleared'
    try:
        os.tcgetpgrp(input_fd)
        has_controlling_tty = True
    except OSError:
        has_controlling_tty = False
    if has_controlling_tty:
        curses.wrapper(run)
    else:
        # On macOS, curses.wrapper() blocks in nocbreak()/endwin() while
        # tearing down a non-controlling PTY if its parent is waiting without
        # draining output. Restore the terminal immediately instead.
        screen = curses.initscr()
        try:
            curses.noecho()
            curses.cbreak()
            screen.keypad(True)
            run(screen)
        finally:
            termios.tcsetattr(input_fd, termios.TCSANOW, input_mode)
            reset = b''.join(value for value in (curses.tigetstr('sgr0'),
                              curses.tigetstr('cnorm'), curses.tigetstr('rmcup')) if value)
            if reset:
                os.write(sys.stdout.fileno(), reset)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('handle')
    show = sub.add_parser('show')
    show.add_argument('url', nargs='?', default=os.environ.get('PAGEGUIDE_CITATION'))
    show.add_argument('--plain', action='store_true')
    open_cmd = sub.add_parser('open')
    open_cmd.add_argument('url')
    open_cmd.add_argument('--target-pane', required=True)
    args = parser.parse_args(argv)
    try:
        if args.action == 'handle': handle_link()
        elif args.action == 'open': open_overlay(args.url, args.target_pane)
        else:
            if not args.url: raise ValueError('No citation supplied.')
            doc, index = load_snapshot(args.url)
            if args.plain: print(plain_excerpt(doc, index))
            elif not sys.stdin.isatty() or not sys.stdout.isatty():
                raise ValueError('Interactive evidence needs a terminal; use --plain for text output.')
            else: view_terminal(doc, index)
        return 0
    except (OSError, ValueError, TypeError) as exc:
        print(f'pageguide: {exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

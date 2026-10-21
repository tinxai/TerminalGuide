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


def save_snapshot(doc, screenshot=None, source_url=None, original_screenshot=None):
    if not doc['annotations']:
        raise ValueError('Citations require at least one annotation.')
    root = storage_dir()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    identifier = uuid.uuid4().hex
    snapshot = dict(doc, version=1, captured_at=datetime.now(timezone.utc).isoformat())
    if screenshot is not None:
        from evidence_image import read_screenshot
        snapshot['screenshot'] = read_screenshot(screenshot)
    if original_screenshot is not None:
        from evidence_image import read_screenshot
        snapshot['original_screenshot'] = read_screenshot(original_screenshot)
    if source_url is not None:
        snapshot['source_url'] = source_url
    if 'source_url' in snapshot:
        from urllib.parse import urlsplit
        parsed = urlsplit(snapshot['source_url'])
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Evidence source URL must be http(s) without embedded credentials.')
    if 'original_screenshot' in snapshot:
        from evidence_image import validate_screenshot
        validate_screenshot(snapshot['original_screenshot'])
        if 'screenshot' not in snapshot:
            raise ValueError('An original screenshot requires its annotated screenshot.')
        if (snapshot['original_screenshot']['width'], snapshot['original_screenshot']['height']) != (snapshot['screenshot']['width'], snapshot['screenshot']['height']):
            raise ValueError('Original and annotated screenshots must have the same dimensions.')
    if 'screenshot' in snapshot:
        from evidence_image import validate_screenshot
        validate_screenshot(snapshot['screenshot'])
        snapshot['version'] = 2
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
    if not isinstance(doc, dict) or doc.get('version') not in (1, 2):
        raise ValueError('Unsupported evidence snapshot format.')
    for key in ('source', 'path', 'title', 'captured_at', 'sha256'):
        if not isinstance(doc.get(key), str):
            raise ValueError(f'Invalid snapshot field: {key}.')
    if hashlib.sha256(doc['source'].encode()).hexdigest() != doc['sha256']:
        raise ValueError('Snapshot hash does not match its source text.')
    if pg.clean(doc['source']) != doc['source']:
        raise ValueError('Snapshot contains terminal control characters.')
    if 'screenshot' in doc:
        from evidence_image import validate_screenshot
        validate_screenshot(doc['screenshot'])
    if 'original_screenshot' in doc:
        from evidence_image import validate_screenshot
        validate_screenshot(doc['original_screenshot'])
        if 'screenshot' not in doc or (doc['original_screenshot']['width'], doc['original_screenshot']['height']) != (doc['screenshot']['width'], doc['screenshot']['height']):
            raise ValueError('Original and annotated screenshots must have the same dimensions.')
    if 'source_url' in doc:
        from urllib.parse import urlsplit
        if not isinstance(doc['source_url'], str) or pg.clean(doc['source_url']) != doc['source_url']:
            raise ValueError('Invalid evidence source URL.')
        parsed = urlsplit(doc['source_url'])
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Invalid evidence source URL.')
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
    if doc.get('source_url'):
        result += ['', 'Website: ' + doc['source_url']]
    if doc.get('screenshot'):
        image = doc['screenshot']
        result += [f"Screenshot: {image['width']}x{image['height']} PNG (embedded, SHA256 {image['sha256'][:12]})",
                   'Open this citation in Herdr to see the screenshot and text together.']
    return '\n'.join(result)


def view_terminal(doc, index):
    from evidence_image import KittyImage
    graphics = KittyImage(doc['screenshot']) if doc.get('screenshot') and os.environ.get('PAGEGUIDE_IMAGES') != 'off' else None
    original = KittyImage(doc['original_screenshot']) if graphics and doc.get('original_screenshot') else None
    try:
        _view_terminal(doc, index, graphics, original)
    finally:
        if graphics is not None:
            graphics.close()
        if original is not None:
            original.close()


def _view_terminal(doc, index, graphics=None, original=None):
    """Browse one immutable snapshot; review marks last for this pane only."""
    import curses
    import termios
    import tty
    input_fd = sys.stdin.fileno()
    try:
        input_mode = termios.tcgetattr(input_fd) if sys.stdin.isatty() else None
    except termios.error:
        input_mode = None
    def run(screen):
        nonlocal index, graphics
        # Some PTY launchers do not provide a controlling TTY, so curses can
        # leave stdin in canonical mode. Ensure single-key commands are read.
        if input_mode is not None:
            tty.setcbreak(input_fd)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        screen.keypad(True)
        try:
            curses.mousemask(curses.ALL_MOUSE_EVENTS)
        except curses.error:
            pass
        colors = {}
        if curses.has_colors():
            try:
                curses.start_color()
                curses.use_default_colors()
                for pair, color in enumerate((curses.COLOR_CYAN, curses.COLOR_GREEN, curses.COLOR_YELLOW), 1):
                    curses.init_pair(pair, color, -1)
                    colors[pair] = curses.color_pair(pair)
            except curses.error:
                pass
        marks = ['unread'] * len(doc['annotations'])
        top, left, query, status = max(0, doc['annotations'][index]['start_line'] - 3), 0, '', ''
        modes = ['image', 'evidence', 'source', 'explanation'] if graphics else ['source', 'explanation']
        mode, note_top, compact_list = modes[0], 0, False
        zoom, pan_x, pan_y = 1.0, 0.5, 0.5
        annotated, showing_original = graphics, False
        def put(y, x, text, attr=0, width=None):
            h, w = screen.getmaxyx()
            if 0 <= y < h and 0 <= x < w - 1:
                try:
                    screen.addnstr(y, x, text, min(w - x - 1, width if width is not None else w), attr)
                except curses.error:
                    pass
        def select(i):
            nonlocal index, top, left, note_top, compact_list
            index = i % len(doc['annotations'])
            top, left, note_top = max(0, doc['annotations'][index]['start_line'] - 3), 0, 0
            compact_list = False
        while True:
            if graphics: graphics.hide()
            screen.erase()
            h, w = screen.getmaxyx()
            if h < 12 or w < 40:
                put(0, 0, 'Resize to 40x12; q/Esc to close')
                screen.refresh()
                if screen.getch() in (ord('q'), 27):
                    return
                continue
            image_area = None
            a = doc['annotations'][index]
            put(0, 0, f"PAGEGUIDE  [{index + 1}/{len(marks)}] {a['label']}", curses.A_BOLD | colors.get(1, 0))
            put(1, 0, f"{doc.get('source_url') or doc['path']}  L{a['start_line']}-{a['end_line']}")
            if graphics:
                put(2, 0, f"Saved {doc['captured_at'][:19]} UTC | {doc['screenshot']['width']}x{doc['screenshot']['height']} | zoom {zoom:.1f}x | {'Original' if showing_original else 'Annotated' if original else 'Screenshot'}")
            else:
                put(2, 0, f"Unread {marks.count('unread')} | Reviewed {marks.count('reviewed')} | Flagged {marks.count('flagged')}  (marks last until close)")
            wide = w >= 100
            sidebar = min(36, w // 3) if wide else 0
            show_list = wide or compact_list
            list_width = sidebar - 1 if wide else w - 1
            list_start = max(0, index - max(0, (h - 7) // 2))
            list_rows = {}
            if show_list:
                put(4, 0, 'CITATIONS  . unread  x reviewed  ! flagged', curses.A_BOLD, list_width)
                for row, i in enumerate(range(list_start, min(len(marks), list_start + h - 7)), 5):
                    item = doc['annotations'][i]
                    symbol = {'unread': '.', 'reviewed': 'x', 'flagged': '!'}[marks[i]]
                    attr = colors.get({'unread': 1, 'reviewed': 2, 'flagged': 3}[marks[i]], 0)
                    if i == index: attr |= curses.A_REVERSE
                    put(row, 0, f"{symbol} {i + 1}. {item['label']}", attr, list_width)
                    list_rows[row] = i
            x = sidebar + 1 if wide else 0
            content_width = w - x - 1
            visible = max(1, h - 10)
            if wide or not compact_list:
                put(3 if graphics else 4, x, '  '.join('[' + m.title() + ']' if m == mode else m.title() for m in modes), curses.A_BOLD)
                put(4 if graphics else 5, x, f"{a.get('kind', 'explanation')} | {marks[index]} | Tab switches view", colors.get(1, 0))
                source_row = 8
                if graphics and mode in ('evidence', 'image'):
                    # A short pane cannot fit a readable image plus source.
                    combined = mode == 'evidence' and h >= 24
                    image_rows = h - 14 if combined else h - 8
                    image_area = (5, x, image_rows, content_width)
                    if combined:
                        source_row = 6 + image_rows
                        visible = max(1, h - source_row - 2)
                    elif mode == 'evidence':
                        put(h - 3, x, 'Short pane: showing image. Press t for captured text.', curses.A_DIM)
                if mode == 'source' or (mode == 'evidence' and (not graphics or h >= 24)):
                    if mode == 'source':
                        put(6, x, a['note'].replace('\n', ' ')[:max(1, content_width - 4)] + ' ...', curses.A_DIM)
                    top = min(max(0, top), max(0, len(doc['lines']) - 1))
                    for y, n in enumerate(range(top, min(len(doc['lines']), top + visible)), source_row):
                        cited = a['start_line'] <= n + 1 <= a['end_line']
                        prefix = f"{'>' if cited else ' '} {n + 1:>5} | "
                        text = doc['lines'][n].expandtabs(4)[left:]
                        put(y, x, prefix + text, (curses.A_BOLD | colors.get(1, 0)) if cited else 0)
                        if query:
                            pos = text.lower().find(query.lower())
                            if pos >= 0:
                                put(y, x + len(prefix) + pos, text[pos:pos + len(query)], curses.A_REVERSE)
                elif mode == 'explanation':
                    paragraphs = [a['note'], '', 'Exact quote:', a.get('quote') or '(No quote recorded)', '',
                                  f"Saved {doc['captured_at']}", f"Snapshot SHA256: {doc['sha256']}",
                                  'Review marks are your reading progress, not a correctness verdict.']
                    if doc.get('source_url'):
                        paragraphs += ['', 'Website: ' + doc['source_url']]
                    if doc.get('screenshot'):
                        paragraphs += ['Screenshot SHA256: ' + doc['screenshot']['sha256']]
                    lines = []
                    for paragraph in paragraphs:
                        lines.extend(textwrap.wrap(paragraph, max(1, content_width)) or [''])
                    note_top = min(max(0, note_top), max(0, len(lines) - visible))
                    for y, line in enumerate(lines[note_top:note_top + visible], 8):
                        put(y, x, line)
            help_text = 'Tab views | i image | t text | +/- zoom | r reviewed | f flag | n/p citation' if graphics else 'n/p citation | r reviewed | f flag | c list | Tab view | / search | ]/[ match'
            if graphics and mode == 'image': help_text = '+/- zoom | arrows pan | 0 fit | Tab views | t text | n/p citation'
            if original: help_text = 'o original/annotated | ' + help_text
            put(h - 2, 0, status or help_text, curses.A_DIM)
            put(h - 1, 0, 'q/Esc close | arrows scroll | e evidence | mouse: select citation / scroll', curses.A_REVERSE)
            screen.refresh()
            if image_area: graphics.draw(*image_area, zoom=zoom, pan_x=pan_x, pan_y=pan_y)
            key = screen.getch()
            status = ''
            if key in (ord('q'), 27): return
            delta = 0
            if key == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, buttons = curses.getmouse()
                    if buttons & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED):
                        if show_list and mx < list_width and my in list_rows:
                            select(list_rows[my])
                        elif my == (3 if graphics else 4) and mx >= x:
                            mode = modes[(modes.index(mode) + 1) % len(modes)]
                    elif buttons & getattr(curses, 'BUTTON4_PRESSED', 0): delta = -3
                    elif buttons & getattr(curses, 'BUTTON5_PRESSED', 0): delta = 3
                except curses.error:
                    pass
            elif key in (curses.KEY_DOWN, ord('j')): delta = 1
            elif key in (curses.KEY_UP, ord('k')): delta = -1
            elif key in (curses.KEY_NPAGE, ord(' ')): delta = visible
            elif key == curses.KEY_PPAGE: delta = -visible
            elif key == curses.KEY_RIGHT:
                if mode == 'image': pan_x = min(1, pan_x + 0.1)
                else: left += 8
            elif key == curses.KEY_LEFT:
                if mode == 'image': pan_x = max(0, pan_x - 0.1)
                else: left = max(0, left - 8)
            elif key in (ord('n'), ord('p')): select(index + (1 if key == ord('n') else -1))
            elif key == ord('r'): marks[index] = 'unread' if marks[index] == 'reviewed' else 'reviewed'
            elif key == ord('f'): marks[index] = 'unread' if marks[index] == 'flagged' else 'flagged'
            elif key == ord('c'): compact_list = not compact_list
            elif key == 9: mode = modes[(modes.index(mode) + 1) % len(modes)]
            elif key == ord('o') and original:
                graphics.hide()
                showing_original = not showing_original
                graphics = original if showing_original else annotated
            elif key == ord('i') and graphics:
                mode, compact_list = ('evidence' if mode == 'image' else 'image'), False
            elif key == ord('t'): mode, compact_list = 'source', False
            elif key in (ord('+'), ord('='), ord('-'), ord('0')) and graphics:
                if key == ord('0'): zoom, pan_x, pan_y = 1.0, 0.5, 0.5
                else: zoom = max(1.0, min(8.0, zoom * (1.4 if key != ord('-') else 1 / 1.4)))
                mode, compact_list = 'image', False
            elif key == ord('e'):
                top, left, mode, compact_list = max(0, a['start_line'] - 3), 0, 'source', False
            elif key in (ord(']'), ord('[')):
                matches = [i for i, line in enumerate(doc['lines']) if query and query.lower() in line.lower()]
                if matches:
                    candidates = [i for i in matches if i > top] if key == ord(']') else [i for i in matches if i < top]
                    top = (candidates[0] if candidates else matches[0]) if key == ord(']') else (candidates[-1] if candidates else matches[-1])
                    mode, compact_list, left = 'source', False, 0
                status = f'{len(matches)} matching lines' if query else 'Use / to search first'
            elif key == ord('/'):
                value = ''
                while True:
                    screen.move(h - 2, 0)
                    screen.clrtoeol()
                    put(h - 2, 0, 'Find source: ' + value)
                    screen.refresh()
                    char = screen.get_wch()
                    if char in ('\n', '\r', curses.KEY_ENTER): break
                    if char == '\x1b': value = ''; break
                    if char in (curses.KEY_BACKSPACE, '\x7f', '\b'): value = value[:-1]
                    elif isinstance(char, str) and char.isprintable() and len(value) < 200: value += char
                query = value
                matches = [i for i, line in enumerate(doc['lines']) if query and query.lower() in line.lower()]
                if matches: top, left = matches[0], 0
                mode, compact_list = 'source', False
                status = f'{len(matches)} matching lines' if query else 'Search cleared'
            if delta:
                if compact_list and not wide: select(index + delta); compact_list = True
                elif mode in ('source', 'evidence'): top += delta
                elif mode == 'image': pan_y = max(0, min(1, pan_y + (0.1 if delta > 0 else -0.1)))
                else: note_top += delta
    if input_mode is None:
        curses.wrapper(run)
        return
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

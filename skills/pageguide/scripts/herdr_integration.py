#!/usr/bin/env python3
"""Local evidence snapshots and a Herdr terminal overlay (Python standard library)."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import subprocess
import sys
import textwrap
import uuid
from annotation_card import draw_annotation_card
from code_style import init_code_palette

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


def save_snapshot(doc, screenshot=None, source_url=None, original_screenshot=None,
                  frames=None, frame_delay_ms=600):
    workspace = doc.get('kind') == 'workspace'
    collection = doc.get('kind') == 'collection'
    if collection:
        from collection_model import validate_collection
        if any(value is not None for value in (screenshot,source_url,original_screenshot,frames)):
            raise ValueError('Collections retain each item\'s own images and URL.')
        doc = validate_collection(doc,verify_all=True)
    elif workspace:
        from workspace_model import validate_workspace
        if any(value is not None for value in (screenshot, source_url, original_screenshot, frames)):
            raise ValueError('Code workspaces cannot include web screenshots.')
        doc = validate_workspace(doc)
    if frames is not None and screenshot is None:
        raise ValueError('Animated evidence needs a still screenshot as its fallback.')
    if not doc['annotations']:
        raise ValueError('Citations require at least one annotation.')
    root = storage_dir()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    identifier = uuid.uuid4().hex
    snapshot = dict(doc, version=4 if collection else 3 if workspace else 1, captured_at=datetime.now(timezone.utc).isoformat())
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
    if frames is not None:
        from evidence_image import read_frames, validate_frame_delay, validate_frames
        snapshot['frames'] = read_frames(frames)
        snapshot['frame_delay_ms'] = validate_frame_delay(int(frame_delay_ms))
        validate_frames(snapshot['frames'], snapshot['screenshot'])
    if 'detail_screenshot' in snapshot or 'evidence_region' in snapshot:
        from evidence_image import validate_detail_region
        validate_detail_region(snapshot)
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
                 end_line=note['end_line'], **({'file': note['file']} if workspace else {}),
                 url=f'https://pageguide.invalid/evidence/{identifier}/{i + 1}')
            for i, note in enumerate(doc['annotations'])]


def load_snapshot(url, verify_crop=True):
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
    return validate_snapshot(json.loads(raw),index,verify_crop)


def validate_snapshot(doc,index,verify_crop=True,verify_images=True):
    """Validate an embedded snapshot without following links or reading files."""
    import pageguide as pg
    if isinstance(doc,dict) and doc.get('version')==4:
        from collection_model import validate_collection,text
        text(doc.get('captured_at'),'capture time',100)
        return validate_collection(doc,selected=index if verify_crop else None),index
    if isinstance(doc, dict) and doc.get('version') == 3:
        from workspace_model import validate_workspace, text
        captured = text(doc.get('captured_at'), 'capture time')
        doc = dict(validate_workspace(doc), version=3, captured_at=captured)
        if not 0 <= index < len(doc['annotations']):
            raise ValueError('Citation number is outside the workspace.')
        return doc, index
    if not isinstance(doc, dict) or doc.get('version') not in (1, 2):
        raise ValueError('Unsupported evidence snapshot format.')
    for key in ('source', 'path', 'title', 'captured_at', 'sha256'):
        if not isinstance(doc.get(key), str):
            raise ValueError(f'Invalid snapshot field: {key}.')
    if hashlib.sha256(doc['source'].encode()).hexdigest() != doc['sha256']:
        raise ValueError('Snapshot hash does not match its source text.')
    if pg.clean(doc['source']) != doc['source']:
        raise ValueError('Snapshot contains terminal control characters.')
    if verify_images and 'screenshot' in doc:
        from evidence_image import validate_screenshot
        validate_screenshot(doc['screenshot'])
    if verify_images and 'original_screenshot' in doc:
        from evidence_image import validate_screenshot
        validate_screenshot(doc['original_screenshot'])
        if 'screenshot' not in doc or (doc['original_screenshot']['width'], doc['original_screenshot']['height']) != (doc['screenshot']['width'], doc['screenshot']['height']):
            raise ValueError('Original and annotated screenshots must have the same dimensions.')
    if verify_images and 'frames' in doc:
        from evidence_image import validate_frame_delay, validate_frames
        if 'screenshot' not in doc:
            raise ValueError('Animated evidence requires a still screenshot.')
        validate_frames(doc['frames'], doc['screenshot'])
        validate_frame_delay(doc.get('frame_delay_ms'))
    if verify_images and verify_crop and ('detail_screenshot' in doc or 'evidence_region' in doc):
        from evidence_image import validate_detail_region
        validate_detail_region(doc)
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
    # The pane verifies the exact crop pixels before display. The link handler
    # checks snapshot/source metadata here without decoding the same full image
    # a second time before launching that pane. Collections validate image
    # pixels on demand rather than eagerly decoding every captured source.
    load_snapshot(url, verify_crop=False)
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
        # Pi can retain an obsolete pane id after its pane is recreated. For a
        # real Herdr link click only, resolve the live focused pane and accept it
        # when it is in the same tab/workspace as the click-origin pane. This
        # avoids OpenCode-only behavior without focusing an unrelated pane.
        trusted_click = context.get('clicked_url') == url
        current = subprocess.run([herdr, 'pane', 'current', '--current'],
                                 capture_output=True, text=True) if trusted_click else None
        live = (json.loads(current.stdout).get('result', {}).get('pane', {})
                if current is not None and current.returncode == 0 else {})
        same_surface = (live.get('workspace_id') == pane.get('workspace_id')
                        and live.get('tab_id') == pane.get('tab_id'))
        if not live.get('focused') or not same_surface:
            raise ValueError('Focus the citation pane first; Herdr overlays open over the active pane.')
        pane = live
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
    # Prefer the live click context. Pi sessions can keep the HERDR_PANE_ID
    # inherited at process startup after Herdr moves or recreates their pane;
    # using that stale environment value caused Pi links to fail while the same
    # links worked in OpenCode. Fall back to the environment only when the host
    # did not provide pane metadata for this click.
    clicked_pane = (context.get('pane_id') or context.get('focused_pane_id')
                    or os.environ.get('HERDR_PANE_ID'))
    open_overlay(url, target_pane=clicked_pane, context=context)


def plain_excerpt(doc, index, number=None):
    if doc.get('kind')=='collection':
        from collection_model import selected_document
        selected,local_index=selected_document(doc,index)
        numbers={item['id']:i+1 for i,item in enumerate(doc['items'])}
        answer='\n\n'.join(claim['text']+' '+''.join(f'[{numbers[key]}]' for key in claim['evidence'])
                            for claim in doc['answer'])
        return doc['title']+'\n\n'+answer+'\n\n'+plain_excerpt(selected,local_index,number=index+1)
    if doc.get('kind') == 'workspace':
        from workspace_model import selected_document
        selected, local_index = selected_document(doc, index)
        return doc['title'] + '\n' + plain_excerpt(selected, local_index, number=index+1)
    a = doc['annotations'][index]
    first, last = max(1, a['start_line'] - 2), min(len(doc['lines']), a['end_line'] + 2)
    result = [f"[{number if number is not None else index + 1}] {a['label']}", f"{doc['path']} : L{a['start_line']}-{a['end_line']}",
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


def annotation_source_location(doc, index):
    """Return the original file path and local line for an annotation."""
    item = doc['annotations'][index]
    line_map, files = doc.get('line_map'), doc.get('files') or []
    if line_map and files:
        file_index, local_line = line_map[item['start_line'] - 1]
        return files[file_index]['path'], local_line
    return doc['path'], item['start_line']


def open_annotation_in_ide(doc, index):
    """Open an annotation's original file in a graphical editor."""
    path, line = annotation_source_location(doc, index)
    return open_path_in_ide(path, line)


def open_path_in_ide(path, line=1):
    """Open any source file at a line in a graphical editor."""
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise OSError(f'Source file is unavailable: {source}')
    location = f'{source}:{line}'
    configured = os.environ.get('PAGEGUIDE_IDE')
    if configured:
        parts = shlex.split(configured)
        if not parts:
            raise OSError('PAGEGUIDE_IDE is empty.')
        has_placeholder = any('{file}' in part or '{line}' in part or '{location}' in part
                              for part in parts)
        command = [part.replace('{file}', str(source)).replace('{line}', str(line))
                   .replace('{location}', location) for part in parts]
        if not has_placeholder:
            command.append(location)
    else:
        command = None
        for editor in ('code', 'cursor', 'codium'):
            executable = shutil.which(editor)
            if executable:
                command = [executable, '--goto', location]
                break
        if command is None and sys.platform == 'darwin':
            bundled_editors = (
                '/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code',
                '/Applications/Cursor.app/Contents/Resources/app/bin/cursor',
            )
            executable = next((item for item in bundled_editors if Path(item).is_file()), None)
            if executable:
                command = [executable, '--goto', location]
        if command is None:
            opener = shutil.which('xdg-open') or shutil.which('open')
            if opener:
                command = [opener, str(source)]
        if command is None:
            raise OSError('No supported IDE found. Set PAGEGUIDE_IDE, for example: code --goto {location}')
    subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)
    return source, line


def working_tree_model(doc):
    """Build a pruned tree of ONLY the files in this diff/evidence snapshot.

    Returns (rows, root_label, from_git). Each row is a dict with: depth, label,
    kind ('dir'|'file'), path (files only), touched (always True for files here),
    file_index. Only directories that contain a diff file appear, and single-child
    directory chains are collapsed (e.g. skills/pageguide) for a compact tree.
    from_git is True when the files sit in a git repo (used to open the tree by
    default only for real repository diffs).
    """
    files = doc.get('files') or []
    if not files:
        # Non-code evidence (web, image, PDF) has no working-tree to anchor to.
        return [], '', False
    resolved = []
    for i, meta in enumerate(files):
        try:
            path = Path(meta['path']).expanduser().resolve()
        except OSError:
            path = Path(meta['path'])
        resolved.append((i, path, meta.get('name') or path.name))
    parents = [str(path.parent) for _, path, _ in resolved]
    try:
        base = Path(os.path.commonpath(parents))
    except ValueError:
        base = resolved[0][1].parent
    # Prefer the git repo root for a friendly label and to gate the default view.
    root, from_git = base, False
    try:
        top = subprocess.run(['git', '-C', str(base), 'rev-parse', '--show-toplevel'],
                             capture_output=True, text=True)
        if top.returncode == 0 and top.stdout.strip():
            root, from_git = Path(top.stdout.strip()), True
    except OSError:
        pass
    # Nest only the diff files, keyed by their path relative to the root.
    tree = {}
    for i, path, name in resolved:
        try:
            rel_parts = path.relative_to(root).parts
        except ValueError:
            rel_parts = (name,)
        node = tree
        for part in rel_parts[:-1]:
            node = node.setdefault(part, {})
        node.setdefault('__files__', []).append((rel_parts[-1], str(path), i))
    rows = []

    def walk(node, depth):
        for name in sorted(k for k in node if k != '__files__'):
            label, child = name, node[name]
            # Collapse single-child directory chains (a/b/c) into one row.
            while True:
                sub_dirs = [k for k in child if k != '__files__']
                if len(sub_dirs) == 1 and not child.get('__files__'):
                    label, child = label + '/' + sub_dirs[0], child[sub_dirs[0]]
                else:
                    break
            rows.append(dict(depth=depth, label=label, kind='dir', path=None,
                             touched=False, file_index=None, ann_index=None))
            walk(child, depth + 1)
        for fname, full, i in sorted(node.get('__files__', [])):
            rows.append(dict(depth=depth, label=fname, kind='file', path=full,
                             touched=True, file_index=i, ann_index=None))

    walk(tree, 0)
    return rows, root.name, from_git


def annotation_copy_text(doc, index, number=None):
    """Build clipboard text from the saved annotation and its exact source."""
    item = doc['annotations'][index]
    lines = '\n'.join(doc['lines'][item['start_line'] - 1:item['end_line']])
    return (f"[{number if number is not None else index + 1}] {item['label']}\n"
            f"{doc['path']}:L{item['start_line']}-{item['end_line']}\n\n"
            f"{item['note']}\n\n{lines}")


def copy_to_clipboard(text):
    """Copy text without a shell; return the clipboard command used."""
    candidates = ([['pbcopy']] if sys.platform == 'darwin' else
                  [['wl-copy'], ['xclip', '-selection', 'clipboard'], ['xsel', '--clipboard', '--input']])
    for command in candidates:
        if shutil.which(command[0]):
            result = subprocess.run(command, input=text, text=True, capture_output=True)
            if result.returncode == 0:
                return command[0]
    raise OSError('No supported system clipboard command is available.')


def mouse_wheel_delta(buttons, curses_module):
    """Return a scroll delta across ncurses, tmux, and macOS wheel encodings.

    tmux reports wheel-down as BUTTON5_PRESSED *or'd with* REPORT_MOUSE_POSITION
    (observed 0x0a000000). That position bit lands inside the button-5 slot the
    old fallback claimed, so it must be stripped before matching; otherwise a
    plain motion report looks like a scroll and a real wheel-down is misread.
    """
    pos = getattr(curses_module, 'REPORT_MOUSE_POSITION', 0)
    buttons &= ~pos
    def mask(button, fallback_shift):
        names = ('RELEASED', 'PRESSED', 'CLICKED')
        value = 0
        for event in names:
            value |= getattr(curses_module, f'BUTTON{button}_{event}', 0)
        # macOS Python omits the BUTTON5 constants; fall back to the standard
        # six-bit slot, but only the press/click bits, never the double/triple
        # bits that collide with REPORT_MOUSE_POSITION.
        return value or sum(1 << (fallback_shift + bit) for bit in range(3))
    up = mask(4, 18)
    down = mask(5, 24) & ~up & ~pos
    if buttons & up:
        return -3
    if buttons & down:
        return 3
    return 0


_SYNTAX = (
    ('comment', re.compile(r'#.*|//.*')),
    ('string', re.compile(r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|`(?:[^`\\]|\\.)*`')),
    ('number', re.compile(r'\b\d[\w.]*\b')),
    ('keyword', re.compile(r'\b(?:const|let|var|function|async|await|return|if|else|elif|'
                           r'for|while|do|break|continue|import|from|export|default|class|'
                           r'def|new|try|except|catch|finally|with|as|in|of|and|or|not|is|'
                           r'lambda|yield|raise|throw|True|False|None|null|true|false|'
                           r'undefined|self|this)\b')),
)


def syntax_segments(text):
    """Split a source line into (substring, token_kind) spans for coloring.

    A deliberately small, language-agnostic lexer (standard library only): it
    tags comments, strings, numbers and common keywords so the code keeps
    editor-like colors, and leaves everything else as 'default'.
    """
    segments, i, length, buffer = [], 0, len(text), []
    def flush():
        if buffer:
            segments.append((''.join(buffer), 'default'))
            buffer.clear()
    while i < length:
        for kind, pattern in _SYNTAX:
            match = pattern.match(text, i)
            if match and match.end() > i:
                flush()
                segments.append((match.group(), kind))
                i = match.end()
                break
        else:
            buffer.append(text[i])
            i += 1
    flush()
    return segments


def view_terminal(doc, index):
    if doc.get('kind')=='collection':
        from collection_evidence import view_collection
        return view_collection(doc,index)
    if doc.get('kind') == 'workspace':
        from workspace_evidence import view_workspace
        return view_workspace(doc, index)
    if doc.get('source_url') or doc.get('screenshot'):
        from web_evidence import view_web
        return view_web(doc, index)
    return _view_code_terminal(doc, index)


def _view_code_terminal(doc, index):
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
        nonlocal index
        # Some PTY launchers do not provide a controlling TTY, so curses can
        # leave stdin in canonical mode. Ensure single-key commands are read.
        if input_mode is not None:
            tty.setcbreak(input_fd)
        # setcbreak can restore terminal flags after curses.wrapper configured
        # the screen. Re-disable echo so typed request text is drawn only by
        # the request bar, never by the terminal at its last cursor position.
        try:
            curses.noecho()
        except curses.error:
            pass
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        screen.keypad(True)
        try:
            curses.mousemask(curses.ALL_MOUSE_EVENTS)
            # Deliver each wheel tick immediately instead of letting ncurses
            # coalesce it into a click sequence, which tmux otherwise drops.
            curses.mouseinterval(0)
        except curses.error:
            pass
        sgr_mouse = False
        try:
            # Ask the terminal for SGR (1006) mouse reporting. Under tmux the
            # legacy X10 encoding misparses plain wheel events, but ncurses does
            # not parse SGR here either, so the sequences arrive as raw ESC[<...
            # keystrokes. We parse them ourselves below; a lone ESC still quits.
            # 1002: report drags, 1006: SGR encoding, 2004: bracketed paste so a
            # paste arrives wrapped and can be ignored instead of run as keys.
            # Kitty's disambiguate mode lets supporting terminals report
            # Command+Enter distinctly as CSI 13;9u without changing ordinary
            # printable-key input.
            os.write(sys.stdout.fileno(), b'\033[?1002h\033[?1006h\033[?2004h\033[>1u')
            sgr_mouse = True
        except OSError:
            pass
        paste_active, paste_tail = False, ''
        def drain_paste(first=None):
            nonlocal paste_active, paste_tail
            screen.nodelay(True)
            try:
                code = first
                for _ in range(100000):
                    if code is None:
                        code = screen.getch()
                    if code == -1:
                        break
                    if 0 <= code < 256:
                        paste_tail = (paste_tail + chr(code))[-6:]
                    if paste_tail.endswith('\x1b[201~'):
                        paste_active, paste_tail = False, ''
                        break
                    code = None
            finally:
                screen.nodelay(False)
        def read_input_escape():
            nonlocal paste_active, paste_tail
            # The ESC was already consumed. Read whatever follows without
            # blocking and classify it: an SGR mouse report returns
            # (button, mx, my, pressed) in 0-based coordinates; a bracketed
            # paste is drained and ignored (so pasted text never runs as
            # commands); anything else is ignored; only a bare ESC returns
            # 'quit'. This guarantees a paste or stray sequence cannot exit or
            # trigger search.
            # Allow fragmented terminal sequences a short inter-byte delay.
            screen.timeout(50)
            try:
                chars = []
                for _ in range(64):
                    code = screen.getch()
                    if code == -1:
                        break
                    chars.append(code)
                    text = ''.join(chr(c) for c in chars if 0 <= c < 256)
                    if text.endswith('[200~'):          # bracketed paste start
                        paste_active, paste_tail = True, ''
                        drain_paste()
                        return 'ignore'
                    if code in (ord('M'), ord('m')):
                        break
                    if text.startswith('[') and code in (ord('A'), ord('B'), ord('u')):
                        break
            finally:
                screen.nodelay(False)
            if not chars:
                return 'quit'
            sequence = ''.join(chr(c) for c in chars if 0 <= c < 256)
            if sequence in ('[13;9u', '[13;5u'):  # Cmd+Enter or Ctrl+Enter
                return 'command_enter'
            if sequence == '[47;5u':
                return 'ctrl_slash'
            # Kitty keyboard disambiguation can leave arrow sequences raw when
            # the local terminfo does not recognize the extended form.
            if sequence in ('[A', '[1;1A'):
                return 'arrow_up'
            if sequence in ('[B', '[1;1B'):
                return 'arrow_down'
            match = re.match(r'\[<(\d+);(\d+);(\d+)([Mm])', sequence)
            if not match:
                return 'ignore'
            return (int(match.group(1)), int(match.group(2)) - 1,
                    int(match.group(3)) - 1, match.group(4) == 'M')
        colors, panels, syntax, tint = init_code_palette(curses)
        marks = ['unread'] * len(doc['annotations'])
        top, left, query, status = max(0, doc['annotations'][index]['start_line'] - 3), 0, '', ''
        mode, note_top, compact_list, focus, search_active = 'source', 0, True, 'tree', False
        # The left sidebar opens on the working-directory tree (like the PageGuide
        # terminal); c switches it to the evidence index, t back to the tree.
        tree_rows, tree_root_name, tree_from_git = working_tree_model(doc)
        left_view, tree_top, tree_sel = 'tree', 0, 0
        # Open the tree positioned on the active evidence file, not at the repo top.
        _active = doc['annotations'][index].get('file')
        if _active is None and doc.get('line_map'):
            _active = doc['line_map'][doc['annotations'][index]['start_line'] - 1][0]
        for _ti, _entry in enumerate(tree_rows):
            if _entry['kind'] == 'file' and _entry['file_index'] == _active:
                tree_sel = _ti
                break
        if not (tree_rows and tree_from_git):
            # Only a real git working directory opens on the tree by default;
            # otherwise keep the original view (t still shows an evidence-file tree).
            left_view, focus, compact_list = 'citations', 'source', False
        # copied: annotation index whose [copy] button shows a check. sel_anchor
        # / sel_cur: (line_index, char_offset) endpoints of a drag selection.
        copied, sel_anchor, sel_cur = None, None, None
        footer_evidence_targets = {}
        PREFIX_LEN = 11  # width of "NN NNNNN | " before the code column
        def put(y, x, text, attr=0, width=None):
            h, w = screen.getmaxyx()
            if 0 <= y < h and 0 <= x < w - 1:
                try:
                    screen.addnstr(y, x, text, min(w - x - 1, width if width is not None else w), attr)
                except curses.error:
                    pass
        def select(i):
            nonlocal index, top, left, note_top
            index = i % len(doc['annotations'])
            top, left, note_top = max(0, doc['annotations'][index]['start_line'] - 3), 0, 0
        def goto_match(forward):
            # Jump to the next/previous line matching the active search term
            # (vim-style n / N). No query yet means nothing to step through.
            nonlocal top, mode, compact_list, left, status
            matches = [i for i, line in enumerate(doc['lines']) if query and query.lower() in line.lower()]
            if matches:
                later = [i for i in matches if i > top] if forward else [i for i in matches if i < top]
                top = (later[0] if later else matches[0]) if forward else (later[-1] if later else matches[-1])
                mode, compact_list, left = 'source', False, 0
            status = f'Match {matches.index(top) + 1}/{len(matches)} for "{query}"' if (query and top in matches) \
                else (f'{len(matches)} matching lines' if query else 'Use / to search first')
        def show_help():
            # A shortcuts panel laid out in four columns; any key closes it.
            columns = [
                ('NAVIGATION', [('↑/↓', 'Move up / down'), ('PgUp/PgDn', 'Scroll faster'),
                                ('g', 'Top / next file'), ('G', 'Bottom / previous file'),
                                ('Tab', 'Next panel'), ('Shift+Tab', 'Previous panel')]),
                ('SEARCH', [('Ctrl+/', 'Toggle search'), ('Enter', 'Next match'),
                            ('Cmd+Enter', 'Previous match')]),
                ('ACTIONS', [('t', 'Working tree'), ('c', 'Evidence index'),
                             ('Enter', 'Show file / citation'), ('Ctrl+Enter', 'Open file in IDE'),
                             ('v', 'View source / evidence'), ('r', 'Reviewed'),
                             ('f', 'Flag'), ('y', 'Copy line or selection')]),
                ('OTHERS', [('?', 'Show this help'), ('q', 'Quit')]),
            ]
            screen.erase()
            hh, ww = screen.getmaxyx()
            put(0, 2, ' PAGEGUIDE ', curses.A_REVERSE | curses.A_BOLD, ww - 1)
            put(0, 14, 'Keyboard & command shortcuts', curses.A_BOLD, ww - 1)
            put(1, 2, ' Ctrl+/  Toggle search mode; type only while search is active', curses.A_DIM, ww - 1)
            put(1, max(3, ww - 14), 'Esc to close', curses.A_DIM, ww - 1)
            col_x = [2, ww // 4 + 1, ww // 2, 3 * ww // 4]
            for ci, (title, entries) in enumerate(columns):
                cx = col_x[ci]
                put(3, cx, title, curses.A_BOLD | colors.get((ci % 6) + 1, 0), ww - 1 - cx)
                for ei, (key, desc) in enumerate(entries):
                    row = 5 + ei
                    if row >= hh - 2:
                        break
                    put(row, cx, f' {key} ', curses.A_REVERSE | curses.A_BOLD, 14)
                    put(row, cx + len(key) + 3, desc, 0, max(1, col_x[ci + 1] - (cx + len(key) + 4)) if ci + 1 < len(col_x) else ww - 1)
            tip = '💡 Tip: type any text in the search box (error, citation, install.sh, ...)'
            put(hh - 1, 2, tip, curses.A_DIM, ww - 1)
            put(hh - 1, max(3, ww - 18), 'Press any key', curses.A_DIM, ww - 1)
            screen.refresh()
            screen.getch()
        def draw_bottom_panel(message='', active=False, value='', searching=False, evidence_index=False):
            """Draw a search field whose highlighted slash means active."""
            hh, ww = screen.getmaxyx()
            footer_evidence_targets.clear()
            input_row, border = hh - 2, colors.get(2, 0) | curses.A_BOLD
            inner = max(1, ww - 3)
            put(hh - 3, 0, '╭' + '─' * inner + '╮', border, ww - 1)
            put(input_row, 0, '│' + ' ' * inner + '│', border, ww - 1)
            put(hh - 1, 0, '╰' + '─' * inner + '╯', border, ww - 1)

            # The slash chip is reverse-video only in search mode.
            slash_attr = (curses.A_REVERSE | curses.A_BOLD) if (active and searching) else (curses.A_BOLD | colors.get(2, 0))
            put(input_row, 2, ' / ', slash_attr, 3)
            if active and searching:
                label = value or 'Search mode — type to filter the source'
                matches = [i for i, line in enumerate(doc['lines'])
                           if value and value.lower() in line.lower()]
                if matches and top in matches:
                    progress = f'Match {matches.index(top) + 1}/{len(matches)}'
                else:
                    progress = f'{len(matches)} matches' if value else 'Search active'
                hint = f'{progress}  │  Enter: next  │  Cmd+Enter: previous  │  Ctrl+/: off'
            elif message:
                label = '✓ ' + message
                hint = '?  shortcuts'
            else:
                label = ('Enter: open selected evidence in IDE' if evidence_index
                         else 'Ctrl+/ to search')
                hint = '[ ↑ ] [ ↓ ] evidence  │  ? shortcuts' if evidence_index else '?  shortcuts'
            hint_x = max(8, ww - len(hint) - 4)
            put(input_row, 6, label, 0 if (active and value) or message or query else curses.A_DIM,
                max(1, hint_x - 8))
            put(input_row, hint_x - 1, '│', border | curses.A_DIM, 1)
            put(input_row, hint_x + 1, hint, curses.A_BOLD, max(1, ww - hint_x - 3))
            if evidence_index and not active:
                first = hint_x + 1
                footer_evidence_targets[(input_row, first, first + 5)] = -1
                footer_evidence_targets[(input_row, first + 6, first + 11)] = 1

        def command_box(initial='', searching=True):
            # Search captures text only after Ctrl+/ activates it. Returns
            # (text, searching, direction); direction is 1 for Enter and -1
            # for Command+Enter. Text is None if the box was cancelled.
            value = initial
            try:
                # Some PTY hosts re-enable echo while handing focus to an
                # overlay. Keep input private to our manually rendered field.
                curses.noecho()
                curses.curs_set(1)
            except curses.error:
                pass
            try:
                while True:
                    hh, ww = screen.getmaxyx()
                    draw_bottom_panel(active=True, value=value, searching=searching)
                    try:
                        screen.move(hh - 2, min(6 + len(value), ww - 2))
                    except curses.error:
                        pass
                    screen.refresh()
                    char = screen.get_wch()
                    if char in ('\n', '\r', curses.KEY_ENTER):
                        return value, searching, 1
                    if char == getattr(curses, 'KEY_COMMAND_ENTER', -1):
                        return value, searching, -1
                    if char in ('\x1f',):
                        return None, False, 0
                    if char == '\x1b':
                        event = read_input_escape()
                        if event == 'command_enter':
                            return value, searching, -1
                        if event == 'ctrl_slash':
                            return None, False, 0
                        return None, searching, 1
                    if char in (curses.KEY_BACKSPACE, '\x7f', '\b'):
                        value = value[:-1]
                    elif isinstance(char, str) and char.isprintable() and len(value) < 200:
                        value += char
            finally:
                try:
                    curses.curs_set(0)
                except curses.error:
                    pass
        def apply_search(value, direction=1):
            # Run a completed command box: open help for a help command, else
            # search. None means the box was cancelled.
            nonlocal query, top, left, mode, compact_list, status
            if value is None:
                return
            if value.strip().lower() in ('help', '?', 'commands'):
                show_help()
                return
            query = value
            matches = [i for i, line in enumerate(doc['lines']) if query and query.lower() in line.lower()]
            if matches:
                top, left = (matches[0] if direction > 0 else matches[-1]), 0
            mode, compact_list = 'source', False
            status = f'{len(matches)} matches for "{query}" — n/N to step' if query else 'Search cleared'
        def run_command(initial=''):
            nonlocal search_active, query, status
            text, is_search, direction = command_box(initial, True)
            if not is_search and direction == 0:
                search_active, query, status = False, '', 'Search off'
            elif text is not None:
                search_active = True
                apply_search(text, direction)
        while True:
            screen.erase()
            h, w = screen.getmaxyx()
            if h < 12 or w < 40:
                put(0, 0, 'Resize to 40x12; q/Esc to close')
                screen.refresh()
                if screen.getch() in (ord('q'), 27):
                    return
                continue
            a = doc['annotations'][index]
            line_map, files = doc.get('line_map'), doc.get('files') or []
            multi_file = bool(line_map and len(files) > 1)
            if multi_file:
                parents = [str(Path(item['path']).parent) for item in files]
                try:
                    breadcrumb = os.path.commonpath(parents)
                except ValueError:
                    breadcrumb = str(Path(files[0]['path']).parent)
                nav_hint = '↑↓ navigate   g/G files   ? help'
                put(0, 0, f'▣  PAGEGUIDE  ›  {breadcrumb}/', curses.A_BOLD | colors.get(1, 0),
                    max(1, w - len(nav_hint) - 3))
                put(0, max(2, w - len(nav_hint) - 1), nav_hint, curses.A_DIM)
                annotation_file = files[a.get('file', line_map[a['start_line'] - 1][0])]
                local_start = line_map[a['start_line'] - 1][1]
                local_end = line_map[a['end_line'] - 1][1]
                put(1, 0, f"EVIDENCE [{index + 1}/{len(marks)}]  {a['label']}  │  "
                    f"{annotation_file['name']} L{local_start}-{local_end}", curses.A_BOLD)
            else:
                put(0, 0, f"PAGEGUIDE / CODE & LOG EVIDENCE  [{index + 1}/{len(marks)}] {a['label']}", curses.A_BOLD | colors.get(1, 0))
                put(1, 0, f"{doc['path']}  L{a['start_line']}-{a['end_line']}")
            put(2, 0, f"Unread {marks.count('unread')} | Reviewed {marks.count('reviewed')} | Flagged {marks.count('flagged')}  (marks last until close)")
            wide = w >= 100
            # The source is the main canvas. The citation index is available on
            # demand with c; otherwise wide panes use the right side for colored
            # callouts connected directly to their source ranges.
            sidebar = min(36, w // 3) if wide and compact_list else 0
            show_list = compact_list
            list_width = sidebar - 1 if sidebar else w - 1
            list_start = max(0, index - max(0, (h - 7) // 2))
            list_rows, callout_rows, copy_targets, tree_row_map = {}, {}, {}, {}
            if show_list and left_view == 'citations':
                list_heading = '[CITATIONS]' if focus == 'citations' else 'CITATIONS'
                put(4, 0, list_heading + '  . unread  x reviewed  ! flagged   t tree', curses.A_BOLD, list_width)
                for row, i in enumerate(range(list_start, min(len(marks), list_start + h - 7)), 5):
                    item = doc['annotations'][i]
                    symbol = {'unread': '.', 'reviewed': 'x', 'flagged': '!'}[marks[i]]
                    attr = colors.get((i % 6) + 1, 0)
                    if i == index: attr |= curses.A_REVERSE
                    put(row, 0, f"{symbol} {i + 1}. {item['label']}", attr, list_width)
                    list_rows[row] = i
            elif show_list:  # left_view == 'tree'
                active_file_index = None
                if files:
                    if line_map:
                        active_file_index = a.get('file', line_map[a['start_line'] - 1][0])
                    elif len(files) == 1:
                        active_file_index = 0
                heading = '[WORKING TREE]' if focus == 'tree' else 'WORKING TREE'
                put(4, 0, f"{heading}  {tree_root_name}   c evidence", curses.A_BOLD, list_width)
                visible_tree = max(1, h - 7)
                tree_sel = min(max(0, tree_sel), max(0, len(tree_rows) - 1))
                if tree_sel < tree_top:
                    tree_top = tree_sel
                elif tree_sel >= tree_top + visible_tree:
                    tree_top = tree_sel - visible_tree + 1
                tree_top = min(max(0, tree_top), max(0, len(tree_rows) - visible_tree))
                for row, ti in enumerate(range(tree_top, min(len(tree_rows), tree_top + visible_tree)), 5):
                    entry = tree_rows[ti]
                    indent = '  ' * entry['depth']
                    if entry['kind'] == 'dir':
                        glyph, name, attr = '▸', entry['label'] + '/', curses.A_BOLD
                    else:  # file
                        glyph = '●' if entry['touched'] else ' '
                        name = entry['label']
                        attr = (colors.get((entry['file_index'] % 6) + 1, 0)
                                if entry['touched'] else curses.A_DIM)
                        if entry['file_index'] is not None and entry['file_index'] == active_file_index:
                            attr |= curses.A_BOLD
                    if ti == tree_sel and focus == 'tree':
                        attr |= curses.A_REVERSE
                    put(row, 0, f"{indent}{glyph} {name}", attr, list_width)
                    tree_row_map[row] = ti
            x = sidebar + 1 if sidebar else 0
            # Keep evidence visible beside both single-file source and stacked
            # file cards. The source cards simply use the remaining canvas.
            # Show the right-side annotation callouts (arrows pointing at the code)
            # in the default source view and alongside the working tree when there
            # is room for three columns.
            panel_width = (min(42, max(30, w // 3))
                           if wide and mode == 'source'
                           and (not show_list
                                or (left_view == 'tree' and sidebar and w >= 120))
                           else 0)
            panel_x = w - panel_width - 1
            content_width = (panel_x - x - 8) if panel_width else w - x - 1
            source_inset = 1 if multi_file else 0
            # Three rows are reserved for the focused search panel.
            visible = max(1, h - 11)
            if not show_list or sidebar:
                source_label = '[Source]' if mode == 'source' else 'Source'
                explanation_label = '[Explanation]' if mode == 'explanation' else 'Explanation'
                focus_marker = ' ◀ focus' if focus == 'source' and show_list else ''
                if multi_file:
                    active_file = line_map[min(max(0, top), len(line_map) - 1)][0]
                    put(4, x, f'{source_label}  {explanation_label}{focus_marker}  │  '
                        f'file {active_file + 1}/{len(files)}', curses.A_BOLD)
                    put(5, x, 'Stacked files  │  g/G next/previous file  │  Tab next evidence  │  v details',
                        colors.get((index % 6) + 1, 0))
                else:
                    put(4, x, f'{source_label}  {explanation_label}{focus_marker}', curses.A_BOLD)
                    put(5, x, f"{a.get('kind', 'explanation')} | {marks[index]} | Tab next | v view | t tree | c index", colors.get((index % 6) + 1, 0))
                if mode == 'source':
                    top = min(max(0, top), max(0, len(doc['lines']) - 1))
                    starts = {it['start_line'] for it in doc['annotations']}
                    line_y, y, n, bottom = {}, 8, top, 8 + visible
                    while n < len(doc['lines']) and y < bottom:
                        at_file_start = False
                        if line_map:
                            file_index, file_lineno = line_map[n]
                            meta = files[file_index]
                            at_file_start = file_lineno == 1
                            # Always identify the card at the top of a scrolled
                            # viewport; subsequent files get a labelled divider.
                            if at_file_start and y > 8:
                                put(y, x, ' FILE SEPARATOR '.center(content_width, '─'),
                                    curses.A_DIM, content_width)
                                y += 1
                                if y >= bottom:
                                    break
                            if at_file_start or n == top:
                                ext = Path(meta['name']).suffix.lstrip('.').lower()
                                extension = {'md': 'MD', 'py': 'PY', 'toml': 'CFG', 'sh': 'SH',
                                             'log': 'LOG', 'js': 'JS', 'ts': 'TS', 'json': 'JSON',
                                             'yml': 'YAML', 'yaml': 'YAML', 'html': 'HTML',
                                             'css': 'CSS', 'txt': 'TXT'}.get(ext, (ext.upper()[:4] or 'TXT'))
                                relative = os.path.relpath(meta['path'], breadcrumb)
                                left_head = f" [{extension}]  {file_index + 1}/{len(files)} │ {meta['name']}   {relative}"
                                right_head = f"{meta['line_count']} lines "
                                room = max(0, content_width - 2)
                                if len(left_head) + len(right_head) < room:
                                    heading = left_head + ' ' * (room - len(left_head) - len(right_head)) + right_head
                                else:
                                    # Preserve the useful right-side line count
                                    # when the evidence panel narrows the card.
                                    left_room = max(0, room - len(right_head))
                                    heading = left_head[:left_room] + right_head[:room - left_room]
                                put(y, x, '╭' + heading.ljust(room) + '╮',
                                    curses.A_BOLD | colors.get((file_index % 6) + 1, 0), content_width)
                                y += 1
                                if y >= bottom:
                                    break
                        else:
                            file_lineno, meta = n + 1, None
                        if (n + 1) in starts and y > 8 and not at_file_start and not multi_file:
                            # Blank spacer row so each evidence region reads as a
                            # separated block, like stacked cards.
                            y += 1
                            if y >= bottom:
                                break
                        owners = [i for i, item in enumerate(doc['annotations'])
                                  if item['start_line'] <= n + 1 <= item['end_line']]
                        owner = index if index in owners else (owners[0] if owners else None)
                        marker = str(owner + 1) if owner is not None else ' '
                        prefix = f"{marker:>2} {file_lineno:>5} | "
                        text = doc['lines'][n].expandtabs(4)[left:]
                        code_x = x + source_inset
                        code_width = content_width - (2 if multi_file else 0)
                        if multi_file:
                            put(y, x, '│', colors.get((file_index % 6) + 1, 0) | curses.A_DIM, 1)
                            put(y, x + content_width - 1, '│',
                                colors.get((file_index % 6) + 1, 0) | curses.A_DIM, 1)
                        # The code keeps editor syntax colors; the evidence color
                        # is used only for the gutter marker and region bracket.
                        marker_attr = (colors.get((owner % 6) + 1, 0) | curses.A_BOLD) if owner is not None else curses.A_DIM
                        region = owner % 6 if owner is not None else None
                        tinted = region is not None and (region, 'default') in tint
                        if tinted:  # fill the code area with the region's tint
                            put(y, code_x + PREFIX_LEN, ' ' * max(0, code_width - PREFIX_LEN),
                                tint[(region, 'default')], max(0, code_width - PREFIX_LEN))
                        put(y, code_x, prefix, marker_attr, code_width)
                        col, limit = code_x + len(prefix), code_x + code_width
                        for chunk, kind in syntax_segments(text):
                            if col >= limit:
                                break
                            attr = tint.get((region, kind), syntax.get(kind, 0)) if tinted else syntax.get(kind, 0)
                            put(y, col, chunk, attr, limit - col)
                            col += len(chunk)
                        if sel_anchor is not None and sel_cur is not None:
                            # Reverse-video the drag selection on this line.
                            (la, oa), (lb, ob) = sorted([sel_anchor, sel_cur])
                            if la <= n <= lb:
                                full = doc['lines'][n].expandtabs(4)
                                s = max(oa if n == la else 0, left)
                                e = max(ob if n == lb else len(full), left)
                                if e > s:
                                    start_col = code_x + PREFIX_LEN + (s - left)
                                    put(y, start_col, full[s:e], curses.A_REVERSE, limit - start_col)
                        if owner is not None:
                            # Draw a colored bracket down the left of the owner's
                            # range (rounded at the first and last line) so each
                            # evidence region reads as a boxed overlay while the
                            # code keeps its own text.
                            item = doc['annotations'][owner]
                            edge = ('╭' if n + 1 == item['start_line']
                                    else '╰' if n + 1 == item['end_line'] else '│')
                            put(y, code_x + len(f"{marker:>2} {n + 1:>5} "), edge,
                                colors.get((owner % 6) + 1, 0) | curses.A_BOLD, 1)
                        if query:
                            pos = text.lower().find(query.lower())
                            if pos >= 0:
                                put(y, code_x + len(prefix) + pos, text[pos:pos + len(query)], curses.A_REVERSE,
                                    max(1, code_width - len(prefix) - pos))
                        line_y[n] = y
                        y += 1
                        n += 1
                        if multi_file and file_lineno == meta['line_count'] and y < bottom:
                            put(y, x, '╰' + '─' * max(0, content_width - 2) + '╯',
                                colors.get((file_index % 6) + 1, 0) | curses.A_DIM, content_width)
                            y += 1
                    if panel_width:
                        panel_header = '  ANNOTATIONS  '.center(panel_width)
                        put(4, panel_x, panel_header, curses.A_BOLD | curses.A_REVERSE, panel_width)
                        visible_notes = [i for i, item in enumerate(doc['annotations'])
                                         if item['end_line'] >= top + 1 and item['start_line'] <= top + visible]
                        # Always include the active citation. Add other visible
                        # cards only when their complete, wrapped text fits; note
                        # text itself is never shortened or given a line cap.
                        candidates = sorted(visible_notes,
                                            key=lambda i: (i != index, doc['annotations'][i]['start_line']))
                        cards, used_rows = [], 0
                        for i in candidates:
                            note_lines = textwrap.wrap(doc['annotations'][i]['note'].replace('\n', ' '),
                                                       max(4, panel_width - 6)) or ['']
                            card_height = len(note_lines) + 5
                            if i == index or used_rows + card_height <= h - 8:
                                cards.append((i, note_lines, card_height))
                                used_rows += card_height
                        next_row = 6
                        cards.sort(key=lambda card: doc['annotations'][card[0]]['start_line'])
                        for position, (i, note_lines, card_height) in enumerate(cards):
                            item = doc['annotations'][i]
                            vis_rows = list(line_y.values()) or [8]
                            target_top = line_y.get(item['start_line'] - 1, min(vis_rows))
                            target_bottom = line_y.get(item['end_line'] - 1, max(vis_rows))
                            last_card_start = max(6, h - 3 - card_height)
                            card_y = min(max(6, target_top - 1, next_row), last_card_start)
                            next_row = card_y + card_height
                            line_attr = colors.get((i % 6) + 1, curses.A_BOLD) | curses.A_BOLD
                            panel_attr = panels.get((i % 6) + 1, curses.A_REVERSE) | curses.A_BOLD
                            # One clean arrow per callout: a left-pointing head at
                            # the region's first visible line, aligned with every
                            # other arrow, elbowing across to the bubble. The
                            # arrowhead column is fixed so the heads line up.
                            source_edge = panel_x - 7
                            lane = panel_x - 2 - (position % 4)
                            anchor = card_y + 1
                            target = max(8, min(target_top, 8 + visible - 1))
                            put(target, source_edge, '◀' + '─' * (lane - source_edge - 1),
                                line_attr, lane - source_edge)
                            if anchor == target:
                                put(target, lane, '─' * (panel_x - lane), line_attr, panel_x - lane)
                            else:
                                down_dir = anchor > target
                                put(target, lane, '┐' if down_dir else '┘', line_attr, 1)
                                for r in range(min(target, anchor) + 1, max(target, anchor)):
                                    put(r, lane, '│', line_attr, 1)
                                put(anchor, lane, ('└' if down_dir else '┌') + '─' * (panel_x - lane - 1),
                                    line_attr, panel_x - lane)
                            # Outlined bubble: a rounded colored border on the default
                            # background, matching the reference callout cards. The
                            # border carries the evidence color; the title and body
                            # text keep their own color underneath.
                            card = draw_annotation_card(put,card_y,panel_x,panel_width,
                                                        i+1,item['label'],note_lines,line_attr,
                                                        body_attr=curses.A_BOLD,button_attr=curses.A_REVERSE,
                                                        copied=copied==i)
                            copy_row = card['copy_row']
                            copy_targets[copy_row] = (i, panel_x)
                            for card_row in range(card_y, card_y + card_height):
                                callout_rows[card_row] = i
                else:
                    paragraphs = [a['note'], '', 'Exact quote:', a.get('quote') or '(No quote recorded)', '',
                                  f"Saved {doc['captured_at']}", f"Snapshot SHA256: {doc['sha256']}",
                                  'Review marks are your reading progress, not a correctness verdict.']
                    lines = []
                    for paragraph in paragraphs:
                        lines.extend(textwrap.wrap(paragraph, max(1, content_width)) or [''])
                    note_top = min(max(0, note_top), max(0, len(lines) - visible))
                    for y, line in enumerate(lines[note_top:note_top + visible], 8):
                        put(y, x, line)
            draw_bottom_panel(message=status, active=search_active, value=query,
                              searching=search_active, evidence_index=show_list)
            # Keep the terminal's input/preedit anchor inside the request field
            # even before request mode starts. macOS input methods otherwise
            # render uncommitted text at the cursor left by the final right-side
            # hint, which looks like typing at the end of the panel.
            try:
                screen.move(h - 2, 6)
            except (AttributeError, curses.error):
                pass
            screen.refresh()
            key = screen.getch()
            status = ''
            if paste_active:
                # Preserve paste mode between packets. A temporarily empty
                # input queue does not turn later pasted q or / into commands.
                drain_paste(key)
                continue
            if search_active and isinstance(key, int) and 32 <= key < 127:
                # Search owns printable keys; evidence shortcuts remain normal
                # only after Ctrl+/ toggles search off.
                run_command(query + chr(key))
                continue
            delta = 0
            def toggle_search():
                nonlocal search_active, query, status
                if search_active:
                    search_active, query, status = False, '', 'Search off'
                else:
                    search_active = True
                    run_command(query)
            def show_tree_file(entry):
                # Reveal the file in the source view (jump to its first evidence).
                nonlocal mode, status
                if entry.get('file_index') is not None and line_map:
                    tgt = next((i for i, it in enumerate(doc['annotations'])
                                if line_map[it['start_line'] - 1][0] == entry['file_index']), None)
                    if tgt is not None:
                        select(tgt); mode = 'source'
                status = f"{entry['label']}  ·  Ctrl+Enter opens it in your IDE"
            def open_tree_file():
                nonlocal status
                if not (tree_rows and 0 <= tree_sel < len(tree_rows)):
                    return
                entry = tree_rows[tree_sel]
                if entry['kind'] != 'file' or not entry.get('path'):
                    return
                try:
                    opened, _ = open_path_in_ide(entry['path'])
                    status = f'Opened {opened.name} in IDE'
                except OSError as exc:
                    status = str(exc)
            def dispatch_click(mx, my):
                nonlocal mode, status, copied, tree_sel
                evidence_step = next((step for (row, start, end), step in footer_evidence_targets.items()
                                      if my == row and start <= mx < end), None)
                if evidence_step is not None:
                    select(index + evidence_step)
                    return 0
                if my == h - 2 and 2 <= mx < 5:
                    toggle_search()
                    return 0
                if my in copy_targets and mx >= copy_targets[my][1]:
                    idx = copy_targets[my][0]
                    try:
                        copy_to_clipboard(annotation_copy_text(doc, idx))
                        copied = idx
                        status = f'Copied evidence {idx + 1} to the clipboard'
                    except OSError as exc:
                        status = str(exc)
                elif show_list and mx < list_width and my in list_rows:
                    select(list_rows[my])
                elif show_list and mx < list_width and my in tree_row_map:
                    tree_sel = tree_row_map[my]
                    entry = tree_rows[tree_sel]
                    if entry['kind'] == 'file' and entry.get('path'):
                        show_tree_file(entry)
                elif panel_width and mx >= panel_x and my in callout_rows:
                    select(callout_rows[my])
                elif my == 4 and mx >= x:
                    mode = 'explanation' if mode == 'source' else 'source'
                return 0
            def char_at(mx, my):
                # File cards insert header, border, and separator rows, so map
                # screen rows back to their actual source line when available.
                n = next((line for line, row in line_y.items() if row == my),
                         max(0, min(top + (my - 8), len(doc['lines']) - 1)))
                off = min(left + max(0, mx - (x + source_inset + PREFIX_LEN)),
                          len(doc['lines'][n].expandtabs(4)))
                return n, off
            def selected_text(a, b):
                (la, oa), (lb, ob) = sorted([a, b])
                rows = doc['lines']
                if la == lb:
                    return rows[la].expandtabs(4)[oa:ob]
                parts = [rows[la].expandtabs(4)[oa:]]
                parts += [rows[n].expandtabs(4) for n in range(la + 1, lb)]
                parts.append(rows[lb].expandtabs(4)[:ob])
                return '\n'.join(parts)
            if key == 27:
                # ESC may begin an SGR mouse sequence or a bracketed paste (both
                # handled here because ncurses does not); only a bare ESC with
                # nothing after it quits, so a paste can never "search and exit".
                event = read_input_escape()
                if event == 'quit':
                    return
                if event == 'ctrl_slash':
                    toggle_search()
                elif event == 'command_enter':
                    if show_list and focus == 'tree':
                        open_tree_file()
                    elif search_active and query:
                        goto_match(False)
                elif event in ('arrow_up', 'arrow_down'):
                    step = -1 if event == 'arrow_up' else 1
                    if show_list and focus == 'citations':
                        select(index + step)
                    elif show_list and focus == 'tree':
                        tree_sel = min(max(0, tree_sel + step), max(0, len(tree_rows) - 1))
                    else:
                        delta = step
                if isinstance(event, tuple):
                    button, mx, my, pressed = event
                    if button & 64:                        # wheel
                        delta = 3 if (button & 1) else -3
                    elif button & 32:                      # drag: motion with a button held
                        if sel_anchor is not None and 8 <= my < 8 + visible:
                            sel_cur = char_at(mx, my)
                    elif (button & 3) == 0:                # left button
                        if pressed:
                            # Keep selection inside the source canvas. Without
                            # the right-hand bound, SGR clicks on a callout's
                            # COPY button were mistaken for source drags and the
                            # button never received the click.
                            if (mode == 'source' and (not show_list or sidebar)
                                    and 8 <= my < 8 + visible and (not multi_file or my in line_y.values())
                                    and x + source_inset + PREFIX_LEN <= mx < x + content_width - source_inset):
                                sel_anchor = sel_cur = char_at(mx, my)
                            else:
                                sel_anchor = sel_cur = None
                                delta = dispatch_click(mx, my)
                        else:                              # release: copy the selection, if any
                            if sel_anchor is not None and sel_cur is not None and sel_cur != sel_anchor:
                                text = selected_text(sel_anchor, sel_cur)
                                try:
                                    copy_to_clipboard(text)
                                    status = f'Copied {len(text)} characters to the clipboard'
                                except OSError as exc:
                                    status = str(exc)
                            sel_anchor = sel_cur = None
            elif key == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, buttons = curses.getmouse()
                    if buttons & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED):
                        delta = dispatch_click(mx, my)
                    else:
                        delta = mouse_wheel_delta(buttons, curses)
                except curses.error:
                    # Under tmux the terminal also emits motion/position reports
                    # that raise here; they are not wheel events, so ignore them
                    # quietly rather than flashing a spurious error.
                    pass
            elif key in (curses.KEY_DOWN, ord('j')):
                if show_list and focus == 'citations': select(index + 1)
                elif show_list and focus == 'tree': tree_sel = min(tree_sel + 1, max(0, len(tree_rows) - 1))
                else: delta = 1
            elif key in (curses.KEY_UP, ord('k')):
                if show_list and focus == 'citations': select(index - 1)
                elif show_list and focus == 'tree': tree_sel = max(0, tree_sel - 1)
                else: delta = -1
            elif key == getattr(curses, 'KEY_SF', -1):
                if show_list and focus == 'citations': select(index + 5)
                elif show_list and focus == 'tree': tree_sel = min(tree_sel + 5, max(0, len(tree_rows) - 1))
                else: delta = visible
            elif key == getattr(curses, 'KEY_SR', -1):
                if show_list and focus == 'citations': select(index - 5)
                elif show_list and focus == 'tree': tree_sel = max(0, tree_sel - 5)
                else: delta = -visible
            elif key in (curses.KEY_NPAGE, ord(' ')): delta = visible
            elif key == curses.KEY_PPAGE: delta = -visible
            elif key == getattr(curses, 'KEY_SRIGHT', -1): left += max(8, content_width // 2)
            elif key == getattr(curses, 'KEY_SLEFT', -1): left = max(0, left - max(8, content_width // 2))
            elif key == curses.KEY_RIGHT:
                if show_list and focus in ('citations', 'tree'):
                    focus = 'source'
                    if not wide: compact_list = False
                else: left += 8
            elif key == curses.KEY_LEFT:
                if show_list and focus == 'source' and left == 0: focus = left_view
                else: left = max(0, left - 8)
            elif key == ord('n'):
                if query: goto_match(True)
                else: select(index + 1)
            elif key == ord('N'):
                if query: goto_match(False)
                else: select(index - 1)
            elif key == ord('p'): select(index - 1)
            elif key == ord('r'): marks[index] = 'unread' if marks[index] == 'reviewed' else 'reviewed'
            elif key == ord('f'): marks[index] = 'unread' if marks[index] == 'flagged' else 'flagged'
            elif key == ord('y'):
                try:
                    copy_to_clipboard(annotation_copy_text(doc, index))
                    copied = index
                    status = f'Copied evidence {index + 1} to the clipboard'
                except OSError as exc:
                    status = str(exc)
            elif key == ord('c'):
                if compact_list and left_view == 'citations':
                    compact_list, focus = False, 'source'
                else:
                    compact_list, left_view, focus = True, 'citations', 'citations'
            elif key == ord('t'):
                if compact_list and left_view == 'tree':
                    compact_list, focus = False, 'source'
                elif tree_rows:
                    compact_list, left_view, focus = True, 'tree', 'tree'
            elif key == 9: select(index + 1)
            elif key == getattr(curses, 'KEY_BTAB', -1): select(index - 1)
            elif key == ord('v'):
                mode = 'explanation' if mode == 'source' else 'source'
                compact_list, focus = False, 'source'
            elif key == ord('e'):
                top, left, mode, compact_list, focus = max(0, a['start_line'] - 3), 0, 'source', False, 'source'
            elif key in (ord(']'), ord('[')): goto_match(key == ord(']'))
            elif key in (ord('g'), ord('G')):
                if multi_file:
                    current_file = line_map[min(max(0, top), len(line_map) - 1)][0]
                    step = 1 if key == ord('g') else -1
                    target_file = (current_file + step) % len(files)
                    top = next(i for i, mapped in enumerate(line_map) if mapped[0] == target_file)
                    status = f"File {target_file + 1}/{len(files)}: {files[target_file]['name']}"
                    left, mode, compact_list = 0, 'source', False
                elif key == ord('g'):
                    top, left, mode, compact_list = 0, 0, 'source', False
                else:
                    top, left, mode, compact_list = max(0, len(doc['lines']) - 1), 0, 'source', False
            elif key in (31,):
                toggle_search()
            elif key == ord('q'): return
            elif key == ord('?'): show_help()
            elif key in ('\n', '\r', 10, 13, curses.KEY_ENTER):
                if show_list and focus == 'citations':
                    try:
                        opened_path, opened_line = open_annotation_in_ide(doc, index)
                        status = f'Opened {opened_path.name}:{opened_line} in IDE'
                    except OSError as exc:
                        status = str(exc)
                elif show_list and focus == 'tree' and tree_rows:
                    entry = tree_rows[min(tree_sel, len(tree_rows) - 1)]
                    if entry['kind'] == 'file' and entry.get('path'):
                        show_tree_file(entry)  # Enter shows it; Ctrl+Enter opens the IDE
                elif search_active and query:
                    goto_match(True)
            elif key == getattr(curses, 'KEY_COMMAND_ENTER', -1):
                if show_list and focus == 'tree':
                    open_tree_file()
                elif search_active and query:
                    goto_match(False)
            if delta:
                if compact_list and not wide and focus == 'tree':
                    tree_sel = min(max(0, tree_sel + delta), max(0, len(tree_rows) - 1))
                elif compact_list and not wide: select(index + delta); compact_list = True
                elif mode == 'source': top += delta
                else: note_top += delta
    def reset_sgr_mouse():
        # Disable the SGR mouse reporting run() enabled, so the shell does not
        # receive stray mouse escapes once the overlay closes.
        try:
            os.write(sys.stdout.fileno(), b'\033[?1002l\033[?1006l\033[?2004l\033[<u')
        except OSError:
            pass
    if input_mode is None:
        try:
            curses.wrapper(run)
        finally:
            reset_sgr_mouse()
        return
    try:
        os.tcgetpgrp(input_fd)
        has_controlling_tty = True
    except OSError:
        has_controlling_tty = False
    if has_controlling_tty:
        try:
            curses.wrapper(run)
        finally:
            reset_sgr_mouse()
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
            reset_sgr_mouse()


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

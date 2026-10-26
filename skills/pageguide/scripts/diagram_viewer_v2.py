"""Full-screen truecolor viewer for diagram-view evidence (Tier 1 + Tier 2).

Renders the v2 diagram straight to the terminal — 24-bit colour, serpentine
braille connectors and OSC 8 source links that code_diagram's curses overlay
cannot emit. Ctrl-clicking an evidence link opens this when the snapshot is a
component diagram; it falls back to the classic curses workspace viewer when the
terminal is not colour-capable or the raw-mode viewer cannot start.

Scroll with the arrows / PgUp / PgDn. Click a stage, card, or connection for semantic zoom;
click the focused card again (or press Enter) to open its exact source in the
classic workspace. Press 0 to restore the map, G to return to the normal
workspace, and Q to close. OSC 8 links remain available in terminals that bypass mouse reporting
with Ctrl/Cmd-click.
"""
import os
import sys

from code_diagram_v2 import render
from workspace_model import resolve_step

FOOTER = (' Q quit · click stage/card to zoom · click line to highlight · click ↗ for source · Esc back · '
          '0 map · ↑/↓ or wheel scroll · G workspace ')
HIGHLIGHT_FOOTER = (' HIGHLIGHT ACTIVE · 0 clear highlight · click focused card/↗ for evidence · '
                    '↑/↓ or wheel scroll · G workspace ')


def footer_text(focus):
    """Keep the reset shortcut visible whenever a component or edge is highlighted."""
    return HIGHLIGHT_FOOTER if focus is not None else FOOTER


def citation_index_for_step(doc, step_index):
    """Map diagram flow order back to the global evidence citation index."""
    file_index, local_index = resolve_step(doc, step_index)
    return next(i for i, note in enumerate(doc['annotations'])
                if note['file_index'] == file_index and note['local_index'] == local_index)


def hit_target(meta, x, y):
    """Return the semantic target at zero-based diagram coordinates."""
    for hit in meta.get('source_hits', []):
        if hit['x'] <= x < hit['x'] + hit['width'] and hit['y'] <= y < hit['y'] + hit['height']:
            return 'source', hit['index']
    for hit in meta.get('stage_hits', []):
        if hit['x'] <= x < hit['x'] + hit['width'] and hit['y'] <= y < hit['y'] + hit['height']:
            return 'stage', hit['group']
    for hit in meta.get('node_hits', []):
        if hit['x'] <= x < hit['x'] + hit['width'] and hit['y'] <= y < hit['y'] + hit['height']:
            return 'node', hit['id']
    for hit in reversed(meta.get('edge_cell_hits', [])):
        if hit['x'] == x and hit['y'] == y:
            return 'edge', hit['edge']
    for hit in reversed(meta.get('edge_hits', [])):
        if hit['x'] <= x < hit['x'] + hit['width'] and hit['y'] <= y < hit['y'] + hit['height']:
            return 'edge', hit['edge']
    return None


def focus_position(kind, value, top):
    """Edge highlighting preserves the reader's viewport; stage zoom resets it."""
    return value, top if kind == 'edge' else 0


def parent_focus(doc, meta):
    """Move one semantic level up: node → stage → system map."""
    if meta.get('focus_edge') is not None:
        return None
    if meta.get('focus_node') is not None:
        return doc['flow'][meta['focus_node']].get('group') or 'Ungrouped'
    if meta.get('focus_group') is not None:
        return None
    return False


def _mouse_event(stream):
    """Read the rest of an SGR mouse packet after ESC [ <."""
    packet = ''
    while len(packet) < 40:
        char = stream.read(1)
        packet += char
        if char in ('M', 'm'):
            break
    try:
        button, x, y = packet[:-1].split(';')
        return int(button), int(x), int(y), packet[-1] == 'M'
    except (ValueError, IndexError):
        return None


def enabled():
    """Default on for any real terminal; a single env var forces the choice."""
    flag = os.environ.get('PAGEGUIDE_DIAGRAM_V2')
    if flag == '0':
        return False
    if flag == '1':
        return True
    return os.environ.get('TERM', '') not in ('', 'dumb')


def view_diagram(doc, index=0, force=False):
    """Returns True when it rendered, False to signal the caller to fall back."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    if not force and not enabled():
        return False
    try:
        import termios
        import tty
    except ImportError:
        return False

    fd = sys.stdin.fileno()
    out = sys.stdout
    saved = termios.tcgetattr(fd)
    handoff = False
    handoff_highlight = False
    selected = index
    focus = None
    top = 0
    try:
        tty.setcbreak(fd)
        # Alternate screen + hidden cursor + SGR mouse clicks. SGR coordinates
        # remain reliable beyond column 223 and let the same hit model power
        # overview, stage and component focus.
        out.write('\x1b[?1049h\x1b[?25l\x1b[?1000h\x1b[?1006h')
        while True:
            try:
                size = os.get_terminal_size()
                cols, lines = size.columns, size.lines
            except OSError:
                cols, lines = 100, 30
            ansi, meta = render(doc, width=cols, root_dir=doc.get('root', '.'), focus=focus)
            rows = ansi.split('\n')
            body = max(1, lines - 1)              # reserve the footer row
            top = max(0, min(top, max(0, len(rows) - body)))
            frame = ['\x1b[2J\x1b[H']             # clear + home
            frame.append('\r\n'.join(rows[top:top + body]))
            frame.append(f'\x1b[0m\x1b[{lines};1H\x1b[7m')
            frame.append(footer_text(focus)[:cols].ljust(cols))
            frame.append('\x1b[0m')
            out.write(''.join(frame))
            out.flush()

            ch = sys.stdin.read(1)
            if ch in ('q', 'Q', '\x03'):
                break
            if ch == '\x1b':
                nxt = sys.stdin.read(1)
                if nxt != '[':
                    parent = parent_focus(doc, meta)
                    if parent is False:
                        break
                    focus, top = parent, 0
                    continue
                code = sys.stdin.read(1)
                if code == '<':
                    event = _mouse_event(sys.stdin)
                    if event and event[3]:
                        button, mouse_x, mouse_y, _ = event
                        if button & 64:
                            top += 3 if button & 1 else -3
                            continue
                        if (button & 3) == 0:
                            target = hit_target(meta, mouse_x - 1, mouse_y - 1 + top)
                            if target:
                                kind, value = target
                                if kind == 'source':
                                    selected = value
                                    handoff = handoff_highlight = True
                                    break
                                if kind in ('stage', 'edge'):
                                    focus, top = focus_position(kind, value, top)
                                else:
                                    step_index = next(i for i, step in enumerate(doc['flow'])
                                                      if step['id'] == value)
                                    selected = citation_index_for_step(doc, step_index)
                                    if focus == value:
                                        handoff = handoff_highlight = True
                                        break
                                    focus, top = value, 0
                elif code == 'A':
                    top -= 1
                elif code == 'B':
                    top += 1
                elif code in ('5', '6'):
                    sys.stdin.read(1)             # consume the trailing '~'
                    top += body if code == '6' else -body
            elif ch == '0':
                focus, top = None, 0
            elif ch in ('g', 'G'):
                handoff = True
                break
            elif ch in ('b', 'B'):
                parent = parent_focus(doc, meta)
                if parent is not False:
                    focus, top = parent, 0
            elif ch in ('\r', '\n'):
                if meta.get('focus_node') is not None:
                    selected = citation_index_for_step(doc, meta['focus_node'])
                    handoff = handoff_highlight = True
                    break
            elif ch == 'k':
                top -= 1
            elif ch == 'j':
                top += 1
            elif ch == ' ':
                top += body
            elif ch in ('c', 'C'):
                handoff = True
                break
    except (OSError, termios.error):
        return False
    finally:
        out.write('\x1b[0m\x1b[?1006l\x1b[?1000l\x1b[?25h\x1b[?1049l')
        out.flush()
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        except termios.error:
            pass

    if handoff:                                    # classic viewer after cleanup
        from terminal_ui import run_terminal
        from workspace_evidence import run_workspace, WorkspaceState
        state = WorkspaceState(doc, selected, highlight=handoff_highlight)
        run_terminal(lambda screen: run_workspace(screen, doc, state))
        if state.open_v2:
            return view_diagram(doc, selected, force=True)
    return True


if __name__ == '__main__':
    from workspace_model import build_workspace
    manifest = sys.argv[1] if len(sys.argv) > 1 else 'examples/diagram-connection/workspace.json'
    if not view_diagram(build_workspace(manifest), force=True):
        print('Not a TTY — run this from an interactive terminal.', file=sys.stderr)
        raise SystemExit(1)

"""Full-screen truecolor viewer for diagram-view evidence (Tier 1 + Tier 2).

Renders the v2 diagram straight to the terminal — 24-bit colour, serpentine
braille connectors and OSC 8 source links that code_diagram's curses overlay
cannot emit. Ctrl-clicking an evidence link opens this when the snapshot is a
component diagram; it falls back to the classic curses workspace viewer when the
terminal is not colour-capable or the raw-mode viewer cannot start.

Scroll with the arrows / PgUp / PgDn, press c for the classic interactive
workspace (files, tree, notes, trace), and Q or Escape to close. Mouse reporting
is intentionally left off so the terminal keeps OSC 8 links Ctrl/Cmd-clickable.
"""
import os
import sys

from code_diagram_v2 import render

FOOTER = (' Q quit · ↑/↓ PgUp/PgDn scroll · c classic viewer · '
          'Ctrl/Cmd-click a file link to open source ')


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
    top = 0
    try:
        tty.setcbreak(fd)
        out.write('\x1b[?1049h\x1b[?25l')          # alt screen, hide cursor
        while True:
            try:
                size = os.get_terminal_size()
                cols, lines = size.columns, size.lines
            except OSError:
                cols, lines = 100, 30
            ansi, _ = render(doc, width=cols, root_dir=doc.get('root', '.'))
            rows = ansi.split('\n')
            body = max(1, lines - 1)              # reserve the footer row
            top = max(0, min(top, max(0, len(rows) - body)))
            frame = ['\x1b[2J\x1b[H']             # clear + home
            frame.append('\r\n'.join(rows[top:top + body]))
            frame.append(f'\x1b[0m\x1b[{lines};1H\x1b[7m')
            frame.append(FOOTER[:cols].ljust(cols))
            frame.append('\x1b[0m')
            out.write(''.join(frame))
            out.flush()

            ch = sys.stdin.read(1)
            if ch in ('q', 'Q', '\x03'):
                break
            if ch == '\x1b':
                nxt = sys.stdin.read(1)
                if nxt != '[':
                    break                         # a lone Escape closes
                code = sys.stdin.read(1)
                if code == 'A':
                    top -= 1
                elif code == 'B':
                    top += 1
                elif code in ('5', '6'):
                    sys.stdin.read(1)             # consume the trailing '~'
                    top += body if code == '6' else -body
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
        out.write('\x1b[0m\x1b[?25h\x1b[?1049l')  # show cursor, leave alt screen
        out.flush()
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        except termios.error:
            pass

    if handoff:                                    # classic viewer after cleanup
        from terminal_ui import run_terminal
        from workspace_evidence import run_workspace, WorkspaceState
        run_terminal(lambda screen: run_workspace(screen, doc, WorkspaceState(doc, index)))
    return True


if __name__ == '__main__':
    from workspace_model import build_workspace
    manifest = sys.argv[1] if len(sys.argv) > 1 else 'examples/diagram-connection/workspace.json'
    if not view_diagram(build_workspace(manifest), force=True):
        print('Not a TTY — run this from an interactive terminal.', file=sys.stderr)
        raise SystemExit(1)

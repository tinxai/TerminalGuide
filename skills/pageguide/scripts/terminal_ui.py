"""Run a curses viewer and restore terminal modes, including non-controlling PTYs."""
import os
import sys


def run_terminal(draw):
    import curses
    import termios
    import tty
    fd=sys.stdin.fileno()
    try:
        saved=termios.tcgetattr(fd) if sys.stdin.isatty() else None
    except termios.error:
        saved=None
    def start(screen):
        if saved is not None: tty.setcbreak(fd)
        draw(screen)
    if saved is None:
        curses.wrapper(start)
        return
    try:
        os.tcgetpgrp(fd)
        controlling=True
    except OSError:
        controlling=False
    try:
        if controlling:
            curses.wrapper(start)
        else:
            screen=curses.initscr()
            try:
                curses.noecho(); curses.cbreak(); screen.keypad(True)
                start(screen)
            finally:
                reset=b''.join(v for v in (curses.tigetstr('sgr0'),curses.tigetstr('cnorm'),curses.tigetstr('rmcup')) if v)
                if reset: os.write(sys.stdout.fileno(),reset)
    finally:
        termios.tcsetattr(fd,termios.TCSANOW,saved)

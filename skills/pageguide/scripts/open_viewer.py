"""Open saved evidence in the current terminal (no Herdr needed), or in a tmux popup."""
import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

HEAD = r'(?:https://pageguide\.invalid/evidence|pageguide://evidence)/'
# A link may have been broken across lines by the terminal or an agent's own wrapping, so allow
# whitespace between its parts when searching pasted text.
URL = re.compile(HEAD + r'\s*((?:[0-9a-f]\s*){16,32})/\s*([1-9][0-9]{0,5})(?![0-9])')
CUT_OFF = re.compile(HEAD + r'(?:\s*[0-9a-f]*)?\s*(?:/\s*)?\Z')  # only the first half of a link
SCRIPT = Path(__file__).resolve().with_name('pageguide.py')
CLIPBOARDS = (['pbpaste'], ['wl-paste', '--no-newline'], ['xclip', '-selection', 'clipboard', '-o'])


def find_url(text):
    """Return the first PageGuide evidence link in text, tolerating Markdown and line breaks."""
    match = URL.search(text or '')
    if not match:
        return None
    identifier = ''.join(match.group(1).split())
    if not 16 <= len(identifier) <= 32:
        return None
    scheme = 'pageguide://evidence' if match.group(0).startswith('pageguide:') else 'https://pageguide.invalid/evidence'
    return f'{scheme}/{identifier}/{match.group(2)}'


def cut_off_link(text):
    """True when text is only the start of a link (a click on the first line of a wrapped one)."""
    return bool(text) and not find_url(text) and bool(CUT_OFF.search(text.strip()))


def newest_link(agent=None, repo=None):
    from evidence_index import entries
    found = entries(agent, repo)
    return found[0]['citations'][0]['url'] if found and found[0].get('citations') else None


def clipboard_url():
    for command in CLIPBOARDS:
        if not shutil.which(command[0]):
            continue
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            continue
        url = find_url(result.stdout) if result.returncode == 0 else None
        if url:
            return url
    return None


def popup_command(url):
    inner = shlex.join([sys.executable, str(SCRIPT), 'open', url])
    return ['tmux', 'display-popup', '-E', '-w', '92%', '-h', '92%', inner]


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py open', description=__doc__)
    parser.add_argument('url', nargs='?', help='Evidence link; defaults to the one on your clipboard')
    parser.add_argument('--latest', action='store_true', help='Open the newest evidence from any agent (see pg inbox)')
    parser.add_argument('--agent', help='With --latest: only this agent')
    parser.add_argument('--repo', help='With --latest: only this repository')
    parser.add_argument('--popup', action='store_true', help='Show it in a tmux popup (run inside tmux)')
    parser.add_argument('--plain', action='store_true', help='Print the evidence as text instead')
    args = parser.parse_args(argv)
    notice = ''
    if args.latest:
        url = newest_link(args.agent, args.repo)
        if not url:
            print('pageguide: no evidence found yet; see pg inbox.', file=sys.stderr)
            return 2
    else:
        url = find_url(args.url) if args.url else clipboard_url()
        if not url and args.url and cut_off_link(args.url):
            # The terminal split the link and only its first line was clicked. Every citation
            # of one answer shares an id, so the newest evidence is usually the right pane;
            # n/p there moves to the other citations.
            url = newest_link()
            if url:
                notice = ('pageguide: that link was cut off by line wrapping; opening the newest evidence '
                          '(press n/p for the other citations).')
    if not url:
        print('pageguide: pass an evidence link (https://pageguide.invalid/evidence/... or pageguide://evidence/...) or copy one first.',
              file=sys.stderr)
        return 2
    if args.popup:
        if not os.environ.get('TMUX') or not shutil.which('tmux'):
            print('pageguide: --popup needs to run inside tmux.', file=sys.stderr)
            return 2
        return subprocess.run(popup_command(url)).returncode
    from setup_env import reexec_in_venv
    reexec_in_venv('pdf')
    if notice:  # after the re-exec, so it is said once
        print(notice, file=sys.stderr)
    from herdr_integration import main as show_main
    return show_main(['show', url] + (['--plain'] if args.plain else []))

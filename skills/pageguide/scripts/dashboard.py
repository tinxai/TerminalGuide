"""Full-screen terminal dashboard: one row per agent, with its evidence, new/seen state and overlaps."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

SCRIPT = Path(__file__).resolve().with_name('pageguide.py')
RISK_REFRESH = 15  # seconds between overlap checks (they run git in each worktree)
KEYS = '↑↓ agent   → evidence   Enter open   r mark seen   u mark new   c recheck overlaps   q quit'


def state_path():
    from herdr_integration import storage_dir
    return storage_dir() / 'dashboard-state.json'


def load_seen():
    try:
        data = json.loads(state_path().read_text(encoding='utf-8'))
        return {x for x in data.get('seen', []) if isinstance(x, str)}
    except (OSError, ValueError, AttributeError):
        return set()


def save_seen(seen):
    try:
        path = state_path()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump({'seen': sorted(seen)[-5000:]}, stream)
    except OSError:
        pass  # the dashboard works without remembering


def build_rows(entries, seen):
    """Group index entries (newest first) into one row per agent and worktree."""
    rows = {}
    for item in entries:
        o = item.get('origin') or {}
        key = (o.get('worktree') or o.get('cwd') or '', o.get('agent', 'unknown'), o.get('label', ''))
        row = rows.setdefault(key, dict(key=key, agent=o.get('agent', 'unknown'), label=o.get('label', ''),
                                        worktree=o.get('worktree') or o.get('cwd') or '',
                                        repo=o.get('repo', ''), branch=o.get('branch', ''),
                                        entries=[], time=item['time']))
        row['entries'].append(item)
    for row in rows.values():
        row['unseen'] = {e['id'] for e in row['entries'] if e['id'] not in seen}
        row['new'] = len(row['unseen'])
        row['citations'] = [(e, c) for e in row['entries'] for c in e.get('citations') or []]
    return sorted(rows.values(), key=lambda r: r['time'], reverse=True)


def row_name(row):
    return ' · '.join(x for x in (row['agent'], row['label']) if x)


def row_where(row):
    return f"{row['repo']}@{row['branch']}" if row['repo'] and row['branch'] else row['repo'] or row['worktree']


def conflict_risks(worktrees):
    """{worktree path: [(other branch, [files])]} for worktrees whose changes overlap."""
    import conflicts
    risks, repos = {}, {}
    for path in worktrees:
        if not path or not Path(path).is_dir():
            continue
        try:
            top = conflicts.git(path, 'rev-parse', '--show-toplevel').stdout.strip()
            common = Path(conflicts.git(top, 'rev-parse', '--git-common-dir').stdout.strip())
            repos.setdefault(str((common if common.is_absolute() else Path(top) / common).resolve()), top)
        except (ValueError, OSError, subprocess.TimeoutExpired):
            continue
    for repo in set(repos.values()):
        try:
            base = conflicts.default_base(repo)
            trees = [(p, b) for p, b in conflicts.list_worktrees(repo) if b != base]
            sets = {p: conflicts.changes(p, base) for p, _ in trees}
        except (ValueError, OSError, subprocess.TimeoutExpired):
            continue
        for i, (pa, ba) in enumerate(trees):
            for pb, bb in trees[i + 1:]:
                overlaps, _ = conflicts.compare(sets[pa], sets[pb])
                if overlaps:
                    files = [p for p, _ in overlaps]
                    risks.setdefault(pa, []).append((bb, files))
                    risks.setdefault(pb, []).append((ba, files))
    return risks


def ago(when):
    from evidence_index import ago as fmt
    return fmt(when)


def render(rows, selected, focus, cite_selected, risks, width, height, now_text=''):
    """Return [(text, style)] lines, padded to the screen. Styles: head, row, sel, new, warn, dim, plain."""
    lines = []
    total_new = sum(r['new'] for r in rows)
    lines.append((f"PageGuide dashboard  ·  {len(rows)} agent{'s' if len(rows) != 1 else ''}  ·  "
                  f"{total_new} new{('  ·  ' + now_text) if now_text else ''}", 'head'))
    lines.append(('', 'plain'))
    if not rows:
        lines.append(('No evidence yet. Agents that cite with the pg skill appear here.', 'dim'))
    list_height = max(3, min(len(rows), (height - 8) // 2 + 1))
    start = max(0, min(selected - list_height + 1, len(rows) - list_height)) if selected >= list_height else 0
    for i, row in enumerate(rows[start:start + list_height], start):
        risk = risks.get(row['worktree']) or []
        status = f"{row['new']} new" if row['new'] else 'seen'
        warn = f"  ⚠ overlaps {', '.join(sorted({b for b, _ in risk}))}" if risk else ''
        text = f"{'▸' if i == selected else ' '} {row_name(row)[:24]:<24} {status:>6}  {ago(row['time']):>9}  {row_where(row)[:28]:<28}{warn}"
        style = 'sel' if i == selected and focus == 'rows' else 'warn' if risk else 'new' if row['new'] else 'row'
        lines.append((text[:width], style))
    if len(rows) > list_height:
        lines.append((f"  … {len(rows) - list_height} more rows (scroll with ↑↓)", 'dim'))
    lines.append(('', 'plain'))
    if rows:
        row = rows[min(selected, len(rows) - 1)]
        lines.append((f"Evidence from {row_name(row)}  ({row_where(row)})", 'head'))
        room = max(2, height - len(lines) - 6)
        cites = row['citations']
        first = max(0, min(cite_selected - room + 1, len(cites) - room)) if cite_selected >= room else 0
        for j, (entry, cite) in enumerate(cites[first:first + room], first):
            mark = '●' if entry['id'] in row['unseen'] else ' '
            text = f"{'▸' if j == cite_selected and focus == 'cites' else ' '} {mark} [{cite['number']}] {cite['label'][:46]:<46}  {ago(entry['time']):>9}"
            lines.append((text[:width], 'sel' if j == cite_selected and focus == 'cites' else 'row'))
        if len(cites) > room:
            lines.append((f"  … {len(cites) - room} more", 'dim'))
        risk = risks.get(row['worktree']) or []
        for other, files in risk[:3]:
            lines.append((f"⚠ Same lines as {other}: {', '.join(files[:4])}", 'warn'))
    while len(lines) < height - 1:
        lines.append(('', 'plain'))
    lines = lines[:height - 1]
    lines.append((KEYS[:width], 'dim'))
    return lines


def mark_row(row, seen, value):
    for e in row['entries']:
        (seen.add if value else seen.discard)(e['id'])


def open_citation(url, screen, curses):
    curses.def_prog_mode()
    curses.endwin()
    try:
        subprocess.run([sys.executable, str(SCRIPT), 'open', url])
    finally:
        curses.reset_prog_mode()
        screen.clear()
        screen.refresh()


def run(args):
    import curses
    from evidence_index import entries

    def load():
        return build_rows(entries(args.agent, args.repo, args.branch, args.label), seen)

    def loop(screen):
        nonlocal seen
        curses.curs_set(0)
        curses.use_default_colors()
        styles = {'plain': 0, 'head': curses.A_BOLD, 'row': 0, 'dim': curses.A_DIM, 'sel': curses.A_REVERSE}
        if curses.has_colors():
            curses.start_color()
            curses.init_pair(1, curses.COLOR_GREEN, -1)
            curses.init_pair(2, curses.COLOR_YELLOW, -1)
            styles.update(new=curses.color_pair(1) | curses.A_BOLD, warn=curses.color_pair(2) | curses.A_BOLD)
        else:
            styles.update(new=curses.A_BOLD, warn=curses.A_BOLD)
        screen.timeout(1000)
        selected = cite = 0
        focus, risks, risk_time = 'rows', {}, 0
        while True:
            seen = load_seen()
            rows = load()
            selected = max(0, min(selected, len(rows) - 1))
            if time.time() - risk_time > RISK_REFRESH and rows:
                risks, risk_time = conflict_risks({r['worktree'] for r in rows}), time.time()
            row = rows[selected] if rows else None
            cite = max(0, min(cite, len(row['citations']) - 1)) if row else 0
            h, w = screen.getmaxyx()
            screen.erase()
            for y, (text, style) in enumerate(render(rows, selected, focus, cite, risks, w - 1, h)):
                try:
                    screen.addstr(y, 0, text, styles.get(style, 0))
                except curses.error:
                    pass
            screen.refresh()
            key = screen.getch()
            if key in (ord('q'), 27):
                return
            if not row:
                continue
            if key in (curses.KEY_DOWN, ord('j')):
                if focus == 'rows':
                    selected, cite = min(selected + 1, len(rows) - 1), 0
                else:
                    cite = min(cite + 1, len(row['citations']) - 1)
            elif key in (curses.KEY_UP, ord('k')):
                if focus == 'rows':
                    selected, cite = max(selected - 1, 0), 0
                else:
                    cite = max(cite - 1, 0)
            elif key in (curses.KEY_RIGHT, ord('l'), 9):
                focus = 'cites' if row['citations'] else 'rows'
            elif key in (curses.KEY_LEFT, ord('h')):
                focus = 'rows'
            elif key in (10, 13, curses.KEY_ENTER) and row['citations']:
                if focus == 'rows':  # newest evidence you have not opened, else the newest
                    target = next(((e, c) for e, c in row['citations'] if e['id'] not in seen), row['citations'][0])
                else:
                    target = row['citations'][cite]
                seen.add(target[0]['id'])
                save_seen(seen)
                open_citation(target[1]['url'], screen, curses)
            elif key == ord('r'):
                mark_row(row, seen, True)
                save_seen(seen)
            elif key == ord('u'):
                mark_row(row, seen, False)
                save_seen(seen)
            elif key == ord('c'):
                risk_time = 0

    seen = load_seen()
    curses.wrapper(loop)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py dashboard',
                                     description='Full-screen view of every agent and its evidence')
    parser.add_argument('--agent')
    parser.add_argument('--repo')
    parser.add_argument('--branch')
    parser.add_argument('--label')
    parser.add_argument('--once', action='store_true', help='Print one frame as text and exit')
    args = parser.parse_args(argv)
    if args.once or not (sys.stdin.isatty() and sys.stdout.isatty()):
        from evidence_index import entries
        seen = load_seen()
        rows = build_rows(entries(args.agent, args.repo, args.branch, args.label), seen)
        risks = conflict_risks({r['worktree'] for r in rows}) if rows else {}
        width = os.get_terminal_size().columns if sys.stdout.isatty() else 100
        for text, _ in render(rows, 0, 'rows', 0, risks, width, 24):
            if text:
                print(text)
        return 0
    return run(args)

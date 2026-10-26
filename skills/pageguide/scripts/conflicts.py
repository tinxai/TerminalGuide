"""Spot where parallel agents' worktrees touch the same lines, with evidence for both sides."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

HUNK = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')
MAX_EVIDENCE = 8


def git(cwd, *args, check=True):
    out = subprocess.run(['git', '-C', str(cwd), *args], capture_output=True, text=True, timeout=60)
    if check and out.returncode:
        raise ValueError(out.stderr.strip() or f'git {args[0]} failed')
    return out


def list_worktrees(repo):
    """[(path, branch)] for every checked-out worktree; branch is a short HEAD when detached."""
    found, current = [], {}
    for line in git(repo, 'worktree', 'list', '--porcelain').stdout.splitlines() + ['']:
        if not line:
            if current.get('worktree') and not current.get('bare'):
                head = current.get('branch', '').removeprefix('refs/heads/') or current.get('HEAD', '')[:8]
                found.append((current['worktree'], head))
            current = {}
        else:
            key, _, value = line.partition(' ')
            current[key] = value or True
    return found


def default_base(repo):
    for ref in ('main', 'master'):
        if git(repo, 'rev-parse', '--verify', '-q', ref, check=False).returncode == 0:
            return ref
    return git(repo, 'rev-parse', '--abbrev-ref', 'HEAD').stdout.strip()


def parse_hunks(diff):
    """{path: [dict(old=(start, end), new=(start, end))]} from `git diff -U0`.

    A pure insertion has an empty old range: start is the line it follows and
    end is start - 1, so it only overlaps a change that spans that line.
    """
    files, path, old, header, created = {}, None, None, False, False
    for line in diff.splitlines():
        if line.startswith('diff --git '):
            path, old, header, created = None, None, True, False
        elif header and line.startswith('--- '):
            created = line == '--- /dev/null'
            old = None if created else line[4:].removeprefix('a/')
        elif header and line.startswith('+++ '):
            path = line[4:].removeprefix('b/') if line != '+++ /dev/null' else old
            if path:
                files.setdefault(path, [])
        elif line.startswith('@@') and path:
            header = False
            m = HUNK.match(line)
            if not m:
                continue
            a, b = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            c, d = int(m.group(3)), int(m.group(4) if m.group(4) is not None else 1)
            files[path].append(dict(old=(a, a + b - 1) if b else (a, a - 1),
                                    new=(c, c + d - 1) if d else (c, c - 1), **({'added': True} if created else {})))
    return files


def changes(worktree, base):
    """Changed line ranges (old side = the shared base) for one worktree, including uncommitted."""
    point = git(worktree, 'merge-base', base, 'HEAD').stdout.strip()
    diff = git(worktree, 'diff', '-U0', '--no-color', '--no-renames', point).stdout
    files = parse_hunks(diff)
    for path in git(worktree, 'ls-files', '--others', '--exclude-standard').stdout.splitlines():
        try:
            count = len((Path(worktree) / path).read_text(encoding='utf-8').splitlines())
        except (OSError, UnicodeDecodeError):
            continue
        files[path] = [dict(old=(0, -1), new=(1, count), added=True)]
    return files


def overlap(a, b):
    """Do two hunks touch the same base lines? An insertion conflicts inside a span or at the same point."""
    (a0, a1), (b0, b1) = a['old'], b['old']
    if a.get('added') and b.get('added'):
        return True  # both created the same new file
    if a1 < a0 and b1 < b0:
        return a0 == b0
    if a1 < a0:
        return b0 <= a0 <= b1
    if b1 < b0:
        return a0 <= b0 <= a1
    return a0 <= b1 and b0 <= a1


def compare(left, right):
    """Findings between two worktrees' change sets: overlapping hunks, and files both touched."""
    overlaps, shared = [], []
    for path in sorted(set(left) & set(right)):
        hits = [(h1, h2) for h1 in left[path] for h2 in right[path] if overlap(h1, h2)]
        (overlaps if hits else shared).append((path, hits))
    return overlaps, shared


def merge_check(repo, branch_a, branch_b):
    """Files git itself cannot merge between two committed branches; None if git is too old."""
    out = git(repo, 'merge-tree', '--write-tree', '--name-only', branch_a, branch_b, check=False)
    if out.returncode == 0:
        return []
    if out.returncode == 1:
        lines = out.stdout.splitlines()[1:]
        return [l for l in lines[:lines.index('')] if l] if '' in lines else [l for l in lines if l]
    return None


def owners(repo_paths):
    """Map worktree path -> 'agent · label' from the evidence index."""
    from evidence_index import describe, entries
    found = {}
    for item in entries():
        o = item.get('origin') or {}
        if o.get('worktree') in repo_paths and o['worktree'] not in found:
            found[o['worktree']] = ' · '.join(x for x in (o.get('agent'), o.get('label')) if x)
    return found


def quote_for(lines, start, end):
    for line in lines[max(0, start - 1):max(start, end)]:
        if line.strip():
            return line.strip()
    return None


def evidence(pairs, title):
    """Cite each overlapping region in both worktrees' files, stacked in one pane.

    pairs: [(label_a, file_a, hunk_a, label_b, file_b, hunk_b)]
    """
    import pageguide as pg
    from herdr_integration import save_snapshot
    specs, owner = [], []
    with tempfile.TemporaryDirectory(prefix='pg-conflicts-') as temp:
        for n, (la, fa, ha, lb, fb, hb) in enumerate(pairs):
            for side, (label, file, hunk) in enumerate(((la, fa, ha), (lb, fb, hb))):
                lines = pg.source_lines(pg.read_source(file))
                start, end = hunk['new']
                start = max(1, min(start, len(lines)))
                end = max(start, min(end, len(lines)))
                quote = quote_for(lines, start, end) or (lines[start - 1] if lines else '')
                if not quote.strip():
                    continue
                note = dict(start_line=start, end_line=end, label=f'{label}: lines {start}-{end}',
                            note=f'{label} changed these lines, which the other agent also changed from the same base.',
                            quote=quote, kind='evidence')
                notes = Path(temp) / f'{n}-{side}.json'
                notes.write_text(json.dumps([note]), encoding='utf-8')
                specs.append((file, str(notes)))
        if not specs:
            return []
        return save_snapshot(pg.combine_sources(specs, title))


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py conflicts',
                                     description='Find where parallel agents (git worktrees) changed the same lines')
    parser.add_argument('--repo', default='.', help='Any folder inside the repository (default: here)')
    parser.add_argument('--base', help='Branch the agents started from (default: main or master)')
    parser.add_argument('--no-cite', action='store_true', help='Report only; do not save evidence')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        repo = git(args.repo, 'rev-parse', '--show-toplevel').stdout.strip()
        base = args.base or default_base(repo)
        trees = [(p, b) for p, b in list_worktrees(repo) if b != base]
        if len(trees) < 2:
            print(f'Need at least two worktrees besides {base} to compare; found {len(trees)}. '
                  'Create them with: git worktree add ../name -b branch', file=sys.stderr)
            return 2
        who = owners({p for p, _ in trees})
        name = {p: (who.get(p) or b) for p, b in trees}
        sets = {p: changes(p, base) for p, _ in trees}
        report, cite = [], []
        for i, (pa, ba) in enumerate(trees):
            for pb, bb in trees[i + 1:]:
                overlaps, shared = compare(sets[pa], sets[pb])
                merge = merge_check(repo, ba, bb)
                report.append(dict(a=name[pa], b=name[pb], branch_a=ba, branch_b=bb,
                                   overlap=[dict(path=p, ranges=[dict(a=h1['new'], b=h2['new']) for h1, h2 in hits])
                                            for p, hits in overlaps],
                                   same_file=[p for p, _ in shared], git_conflicts=merge))
                for path, hits in overlaps:
                    for h1, h2 in hits[:2]:
                        cite.append((name[pa], str(Path(pa) / path), h1, name[pb], str(Path(pb) / path), h2))
        links = []
        if cite and not args.no_cite:
            cite = [c for c in cite if Path(c[1]).is_file() and Path(c[4]).is_file()][:MAX_EVIDENCE]
            links = evidence(cite, f'Overlapping changes ({len(cite)} regions)')
        if args.json:
            print(json.dumps(dict(base=base, pairs=report, citations=links), ensure_ascii=True))
            return 0
        print(f'Base {base} · {len(trees)} worktrees')
        for item in report:
            head = '⚠ CONFLICT RISK' if item['overlap'] else '  SAME FILE    ' if item['same_file'] else '  no overlap   '
            print(f"\n{head}  {item['a']}  ×  {item['b']}")
            for o in item['overlap']:
                spans = ', '.join(f"{r['a'][0]}-{max(r['a'][0], r['a'][1])} vs {r['b'][0]}-{max(r['b'][0], r['b'][1])}"
                                  for r in o['ranges'])
                print(f"  both edited {o['path']}  (lines {spans})")
            for path in item['same_file']:
                print(f'  both touched {path}, different lines')
            if item['git_conflicts']:
                print('  git cannot merge the committed branches: ' + ', '.join(item['git_conflicts']))
            elif item['git_conflicts'] == [] and item['overlap']:
                print('  (uncommitted overlap; git merges the committed branches cleanly)')
        if links:
            print('\nEvidence for the overlapping lines (both sides stacked):')
            for c in links:
                print(f"  [{c['number']}] {c['label']}  {c['url']}")
            if os.environ.get('HERDR_ENV') == '1':
                print('Ctrl-click a link in Herdr to open it, or run: pg open --latest')
            else:
                print('Open it with: pg open --latest   (or copy a link and run: pg open LINK).')
                print('A terminal can open links on click: Shift-click in WezTerm, Cmd-click in iTerm2 (see the README).')
        return 0
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(f'pageguide: {exc}', file=sys.stderr)
        return 2

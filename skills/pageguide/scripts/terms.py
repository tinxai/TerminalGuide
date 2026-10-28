"""Terms the user has already met: a small local list so agents explain only what is new."""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys

RECHECK_DAYS = 30  # an explained term is glossed again after this long; a known one never is
MAX_TERMS = 2000
MAX_MEANING = 300


def terms_path():
    from herdr_integration import storage_dir
    return storage_dir().parent / 'terms.json'


def now():
    return datetime.now(timezone.utc)


def current_scope(cwd=None):
    from evidence_index import git_info
    return git_info(cwd or os.getcwd()).get('repo') or 'global'


def load(path=None):
    path = path or terms_path()
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    rows = data.get('terms') if isinstance(data, dict) else None
    return [r for r in rows if isinstance(r, dict) and r.get('term')] if isinstance(rows, list) else []


def save(rows, path=None):
    path = path or terms_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    temp.write_text(json.dumps({'terms': rows[-MAX_TERMS:]}, indent=1), encoding='utf-8')
    os.replace(temp, path)


def norm(term):
    return ' '.join(str(term).lower().split())


def find(rows, term, scope):
    """The entry for this scope, else the global one."""
    key = norm(term)
    local = [r for r in rows if norm(r['term']) == key and r.get('scope') == scope]
    wide = [r for r in rows if norm(r['term']) == key and r.get('scope') == 'global']
    return (local or wide or [None])[0]


def status(entry, when=None):
    """new, explained (recently), regloss (explained long ago) or known."""
    if not entry:
        return 'new'
    if entry.get('status') == 'known':
        return 'known'
    try:
        seen = datetime.fromisoformat(entry['last_explained'])
    except (KeyError, ValueError):
        return 'regloss'
    return 'explained' if (when or now()) - seen < timedelta(days=RECHECK_DAYS) else 'regloss'


def check(terms, scope, path=None):
    rows = load(path)
    return [dict(term=t, status=status(find(rows, t, scope)),
                 meaning=(find(rows, t, scope) or {}).get('meaning', '')) for t in terms]


def add(term, meaning, scope, path=None):
    term = ' '.join(term.split())
    meaning = ' '.join(meaning.split())[:MAX_MEANING]
    if not term or not meaning:
        raise ValueError('A term and its plain meaning are both required.')
    rows = load(path)
    stamp = now().isoformat(timespec='seconds')
    for row in rows:
        if norm(row['term']) == norm(term) and row.get('scope') == scope:
            row.update(meaning=meaning, last_explained=stamp, count=row.get('count', 1) + 1)
            break
    else:
        rows.append(dict(term=term, scope=scope, meaning=meaning, status='explained',
                         first_seen=stamp, last_explained=stamp, count=1))
    save(rows, path)


def mark_known(term, scope, path=None):
    """Mark in the narrowest scope that has the term; create a bare entry when none exists."""
    rows = load(path)
    for row in rows:
        if norm(row['term']) == norm(term) and row.get('scope') in (scope, 'global'):
            row['status'] = 'known'
            break
    else:
        stamp = now().isoformat(timespec='seconds')
        rows.append(dict(term=' '.join(term.split()), scope=scope, meaning='', status='known',
                         first_seen=stamp, last_explained=stamp, count=0))
    save(rows, path)


def forget(term, path=None):
    """Remove the term from every scope so the next answer explains it again."""
    rows = load(path)
    kept = [r for r in rows if norm(r['term']) != norm(term)]
    save(kept, path)
    return len(rows) - len(kept)


def describe(rows, everything=False, scope=None):
    shown = [r for r in rows if everything or r.get('scope') in (scope, 'global')]
    if not shown:
        return 'No terms saved yet.'
    lines = []
    for row in sorted(shown, key=lambda r: norm(r['term'])):
        mark = 'known' if row.get('status') == 'known' else f"seen {row.get('count', 1)}x"
        where = f" [{row['scope']}]" if everything else ''
        lines.append(f"{row['term']}{where} ({mark})" + (f": {row['meaning']}" if row.get('meaning') else ''))
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pg terms', description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    for name, text in (('check', 'Which of these terms still need an explanation?'),
                       ('known', 'Stop explaining these terms'),
                       ('forget', 'Explain these terms again next time')):
        p = sub.add_parser(name, help=text)
        p.add_argument('terms', nargs='+')
        if name == 'check':
            p.add_argument('--json', action='store_true')
    p = sub.add_parser('add', help='Save a term you just explained, with its plain meaning')
    p.add_argument('term')
    p.add_argument('meaning')
    p = sub.add_parser('list', help='Show saved terms')
    p.add_argument('--all', action='store_true', help='Terms from every project')
    for p in sub.choices.values():
        p.add_argument('--global', dest='wide', action='store_true', help='Apply to every project')
    args = parser.parse_args(argv)
    scope = 'global' if args.wide else current_scope()
    try:
        if args.action == 'check':
            result = check(args.terms, scope)
            if args.json:
                print(json.dumps(result, indent=1))
            else:
                for r in result:
                    print(f"{r['status']:<9} {r['term']}" + (f" - {r['meaning']}" if r['meaning'] else ''))
        elif args.action == 'add':
            add(args.term, args.meaning, scope)
            print(f'Saved "{args.term}" ({scope}).')
        elif args.action == 'known':
            for term in args.terms:
                mark_known(term, scope)
            print(f"Marked known: {', '.join(args.terms)}")
        elif args.action == 'forget':
            print(f"Removed {sum(forget(t) for t in args.terms)} entries.")
        else:
            print(describe(load(), args.all, scope))
    except ValueError as error:
        print(f'pg terms: {error}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

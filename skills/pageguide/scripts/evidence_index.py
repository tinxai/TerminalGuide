"""Who made each citation: a small index beside the snapshots, and the inbox that lists it."""
import argparse
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

MAX_LINE = 20000
LISTED = 50  # citations kept per entry
_BATCH_ORIGIN = ContextVar('pageguide_batch_origin', default=None)


def index_path():
    from herdr_integration import storage_dir
    return storage_dir() / 'index.jsonl'


AGENT_COMMANDS = ('claude', 'codex', 'pi', 'opencode')  # names these agents run under


def env_agents(env):
    """Agents whose variables are present. A child started by another agent has both."""
    found = []
    ai = (env.get('AI_AGENT') or '').split('/')[0].split('_')[0].lower()
    if env.get('PI_CODING_AGENT') or ai == 'pi':
        found.append('pi')
    if any(k.startswith('CODEX_') for k in env) or ai == 'codex':
        found.append('codex')
    if any(k.startswith('OPENCODE') for k in env) or ai == 'opencode':
        found.append('opencode')
    if env.get('CLAUDECODE') or any(k.startswith('CLAUDE_CODE_') for k in env) or ai.startswith('claude'):
        found.append('claude')
    return found


RUNNERS = ('node', 'python', 'python3', 'sh', 'bash', 'zsh', 'env', 'bun', 'deno')


def command_agent(command):
    """Which known agent a process command line is (claude, codex, pi, opencode), else None."""
    words = (command or '').strip().split()
    for word in words[:2]:
        name = Path(word).name
        if name in AGENT_COMMANDS:
            return name
        if name not in RUNNERS:
            break
    return None


def libproc_info(pid):
    """(parent pid, agent name or None) from macOS libproc, which works inside the Codex sandbox
    where /bin/ps is blocked. None when libproc is unavailable or the process is gone."""
    if sys.platform != 'darwin':
        return None
    try:
        import ctypes

        class Bsd(ctypes.Structure):  # struct proc_bsdinfo (136 bytes)
            _fields_ = [('flags', ctypes.c_uint32), ('status', ctypes.c_uint32), ('xstatus', ctypes.c_uint32),
                        ('pid', ctypes.c_uint32), ('ppid', ctypes.c_uint32)] + \
                       [(f'id{n}', ctypes.c_uint32) for n in range(7)] + \
                       [('comm', ctypes.c_char * 16), ('name', ctypes.c_char * 32), ('rest', ctypes.c_char * 40)]
        lib = ctypes.CDLL('/usr/lib/libproc.dylib')
        info, path = Bsd(), ctypes.create_string_buffer(4096)
        if lib.proc_pidinfo(int(pid), 3, 0, ctypes.byref(info), ctypes.sizeof(info)) <= 0:
            return None
        got = lib.proc_pidpath(int(pid), path, 4096)
        exe = Path(path.value.decode('utf-8', 'replace')) if got > 0 else Path('')
        names = [exe.name, info.comm.decode('utf-8', 'replace'), info.name.decode('utf-8', 'replace'), *exe.parts[:-1]]
        return info.ppid, next((n for n in names if n in AGENT_COMMANDS), None)
    except (OSError, AttributeError, ValueError):
        return None


def ps_info(pid):
    """(parent pid, agent name or None) from `ps`; None when ps cannot run or the process is gone."""
    try:
        out = subprocess.run(['ps', '-o', 'ppid=,command=', '-p', str(pid)], capture_output=True,
                             text=True, timeout=3).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if not out:
        return None
    parent, _, command = out.partition(' ')
    return (int(parent) if parent.strip().isdigit() else 0), command_agent(command)


def walk_agents(info, pid, depth):
    start = pid
    for _ in range(depth):
        found = info(pid)
        if not found:
            return None, None
        parent, name = found
        if name and pid != start:
            return name, pid
        if parent <= 1:
            return None, None
        pid = parent
    return None, None


def proc_info(pid, proc_root='/proc'):
    """Read Linux parent/command metadata directly, avoiding a ps process per ancestor."""
    if not sys.platform.startswith('linux'):
        return None
    try:
        root = Path(proc_root) / str(int(pid))
        stat = (root / 'stat').read_text()
        # comm is parenthesized and can contain spaces or ')' characters.
        fields = stat[stat.rfind(')') + 2:].split()
        command = (root / 'cmdline').read_bytes().replace(b'\0', b' ').decode('utf-8', 'replace').strip()
        if not command:
            return None
        return int(fields[1]), command_agent(command)
    except (OSError, ValueError, IndexError):
        return None


def ancestor_agent_process(pid=None, depth=12):
    """(name, pid) of the nearest parent process that is a known agent; (None, None) if unsure.

    Tries libproc first, then native Linux /proc with ps only as a fallback."""
    pid = pid or os.getpid()
    def native_or_ps(process):
        return proc_info(process) or ps_info(process)
    for info in (libproc_info, native_or_ps):
        name, found = walk_agents(info, pid, depth)
        if name:
            return name, found
    return None, None


def ancestor_agent(pid=None, depth=12):
    """The nearest parent process that is a known agent, by command name; None if unsure."""
    return ancestor_agent_process(pid, depth)[0]


def agent_name(env=None, ancestor=ancestor_agent):
    """Which coding agent is running this command. PAGEGUIDE_AGENT wins.

    Environment variables are inherited, so an agent started from inside another
    one shows both. Then the nearest agent process above us decides."""
    env = os.environ if env is None else env
    if env.get('PAGEGUIDE_AGENT'):
        return env['PAGEGUIDE_AGENT'].strip()[:40]
    found = env_agents(env)
    if len(found) == 1:
        return found[0]
    if found:
        near = ancestor()
        return near if near in found else found[0]
    return (env.get('AI_AGENT') or 'unknown').split('/')[0].strip()[:40] or 'unknown'


def session_id(env=None, agent=None):
    env = os.environ if env is None else env
    agent = agent or agent_name(env)
    keys = dict(pi=('PI_SESSION_ID',), codex=('CODEX_THREAD_ID', 'CODEX_SESSION_ID'),
                claude=('CLAUDE_CODE_SESSION_ID',)).get(agent, ())
    for key in ('PAGEGUIDE_SESSION',) + keys:
        if env.get(key):
            return env[key].strip()[:8]
    return ''


def git_info(cwd):
    """Repository name, branch and worktree folder for cwd; empty outside Git."""
    try:
        out = subprocess.run(['git', '-C', str(cwd), 'rev-parse', '--show-toplevel', '--git-common-dir',
                              '--abbrev-ref', 'HEAD'], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    lines = out.stdout.split('\n')
    if out.returncode or len(lines) < 3:
        return {}
    top, common, branch = lines[0], Path(lines[1]), lines[2]
    common = common if common.is_absolute() else Path(cwd) / common
    return dict(repo=common.resolve().parent.name, branch=branch, worktree=top)


def origin(cwd=None, env=None):
    env = os.environ if env is None else env
    cwd = cwd or os.getcwd()
    near, near_pid = ancestor_agent_process()
    agent = agent_name(env, ancestor=lambda: near)
    data = dict(agent=agent, agent_pid=near_pid if near == agent else None,
                session=session_id(env, agent), label=(env.get('PAGEGUIDE_LABEL') or '').strip()[:60],
                cwd=str(cwd), **git_info(cwd))
    return {k: v for k, v in data.items() if v}


@contextmanager
def batch_origin(cwd=None):
    """One provenance lookup for a batch; restore context even on cancellation."""
    cached = _BATCH_ORIGIN.get()
    token = _BATCH_ORIGIN.set(cached if cached is not None else origin(cwd))
    try:
        yield
    finally:
        _BATCH_ORIGIN.reset(token)


def record(identifier, doc, citations, cwd=None):
    """Append one line; failing to index must never stop a citation being saved."""
    try:
        entry = dict(id=identifier, time=datetime.now(timezone.utc).isoformat(),
                     kind=doc.get('kind') or 'source', title=str(doc.get('title') or doc.get('path') or '')[:200],
                     origin=dict(_BATCH_ORIGIN.get()) if _BATCH_ORIGIN.get() is not None else origin(cwd),
                     citations=[dict(number=c['number'], label=str(c['label'])[:120], url=c['url'])
                                for c in citations[:LISTED]])
        line = json.dumps(entry, ensure_ascii=True)
        if len(line) > MAX_LINE:
            entry['citations'] = entry['citations'][:5]
            line = json.dumps(entry, ensure_ascii=True)
        path = index_path()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, 'a', encoding='utf-8') as stream:
            stream.write(line + '\n')
    except Exception:
        pass


def entries(agent=None, repo=None, branch=None, label=None, since=None):
    """Newest first. repo matches the repository name or the worktree path."""
    try:
        lines = index_path().read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    found = []
    for line in reversed(lines):
        try:
            item = json.loads(line)
            when = datetime.fromisoformat(item['time'])
        except (ValueError, KeyError):
            continue
        o = item.get('origin') or {}
        if since and when < since:
            break
        if agent and o.get('agent') != agent:
            continue
        if repo and repo not in (o.get('repo'), o.get('worktree')):
            continue
        if branch and o.get('branch') != branch:
            continue
        if label and o.get('label') != label:
            continue
        found.append(item)
    return found


def lookup(identifier):
    for item in entries():
        if item.get('id') == identifier:
            return item.get('origin') or {}
    return {}


def describe(o):
    """One short line: claude · auth-refactor · repo@branch."""
    where = f"{o['repo']}@{o['branch']}" if o.get('repo') and o.get('branch') else o.get('repo', '')
    return ' · '.join(x for x in (o.get('agent'), o.get('label'), where) if x)


def parse_since(text):
    match = re.fullmatch(r'(\d+)\s*([smhd])', text.strip())
    if not match:
        raise ValueError('Use --since like 30m, 2h or 1d.')
    seconds = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400}[match.group(2)]
    return datetime.now(timezone.utc) - timedelta(seconds=int(match.group(1)) * seconds)


def ago(when, now=None):
    seconds = int(((now or datetime.now(timezone.utc)) - datetime.fromisoformat(when)).total_seconds())
    for size, unit in ((86400, 'd'), (3600, 'h'), (60, 'm')):
        if seconds >= size:
            return f'{seconds // size}{unit} ago'
    return 'just now'


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py inbox',
                                     description='List recent evidence from every agent on this machine, newest first')
    parser.add_argument('--agent', help='Only this agent (claude, codex, ...)')
    parser.add_argument('--repo', help='Only this repository name or worktree path')
    parser.add_argument('--branch')
    parser.add_argument('--label', help='Only this PAGEGUIDE_LABEL')
    parser.add_argument('--since', help='Only newer than this, such as 30m, 2h or 1d')
    parser.add_argument('-n', '--limit', type=int, default=20)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('--watch', nargs='?', type=float, const=2.0, metavar='SECONDS',
                        help='Keep refreshing (default every 2s) until Ctrl-C')
    args = parser.parse_args(argv)
    try:
        since = parse_since(args.since) if args.since else None
    except ValueError as exc:
        print('pageguide: ' + str(exc), file=sys.stderr)
        return 2
    if args.watch and not args.json:
        return watch(args, since)
    found = entries(args.agent, args.repo, args.branch, args.label, since)[:max(1, args.limit)]
    if args.json:
        print(json.dumps(found, ensure_ascii=True))
        return 0
    show(found)
    return 0


def show(found):
    if not found:
        print('No evidence yet. New citations are listed here with the agent that made them.')
        return
    for item in found:
        o, cites = item.get('origin') or {}, item.get('citations') or []
        print(f"{ago(item['time']):>9}  {describe(o) or 'unknown'}  ({len(cites)} citation{'s' if len(cites) != 1 else ''})")
        for c in cites[:3]:
            print(f"           [{c['number']}] {c['label']}  {c['url']}")
        if len(cites) > 3:
            print(f"           ... {len(cites) - 3} more in the first link's pane")


def watch(args, since, sleep=time.sleep, rounds=None):
    """Redraw the inbox until interrupted; new entries are marked with *."""
    seen, first, count = set(), True, 0
    try:
        while rounds is None or count < rounds:
            found = entries(args.agent, args.repo, args.branch, args.label, since)[:max(1, args.limit)]
            fresh = {item['id'] for item in found} - seen
            if sys.stdout.isatty():
                print('\033[2J\033[H', end='')
            print(f"PageGuide inbox  ·  refreshing every {args.watch:g}s  ·  Ctrl-C to stop"
                  + ('' if first else f"  ·  {len(fresh)} new" if fresh else ''))
            for item in found:
                if item['id'] in fresh and not first:
                    item = dict(item, origin=dict(item.get('origin') or {}, agent='* ' + str((item.get('origin') or {}).get('agent', ''))))
                show([item])
            if not found:
                show(found)
            seen |= {item['id'] for item in found}
            first, count = False, count + 1
            sleep(args.watch)
    except KeyboardInterrupt:
        pass
    return 0

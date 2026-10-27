"""Fetch GitHub source files into a local mirror for a PageGuide workspace.

The mirror is a plain directory of source files plus ``github.json`` metadata.
Each selected file records the immutable commit URL used for line anchors, so a
PageGuide workspace can open the same code locally and link back to the exact
GitHub blob line range. The helper uses only the Python standard library.
"""
import fnmatch
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request

API = 'https://api.github.com'
RAW = 'https://raw.githubusercontent.com'
MAX_FILES = 64
MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_TOTAL_BYTES = 40 * 1024 * 1024
MIRROR_MARKER = '.pageguide-github-mirror'
LINE_RE = re.compile(r'L([0-9]+)(?:-L?([0-9]+))?\Z')
DEFAULT_EXTENSIONS = {
    '.astro', '.bash', '.c', '.cc', '.cfg', '.cjs', '.clj', '.cljs', '.cmake',
    '.coffee', '.cpp', '.cs', '.css', '.cxx', '.dart', '.dockerfile', '.edn',
    '.ejs', '.elm', '.erl', '.ex', '.exs', '.go', '.graphql', '.h', '.handlebars',
    '.hbs', '.hh', '.hpp', '.hs', '.html', '.ini', '.java', '.jl', '.js', '.json',
    '.jsx', '.kt', '.kts', '.less', '.lua', '.m', '.md', '.mjs', '.ml', '.mm',
    '.nix', '.php', '.pl', '.pm', '.proto', '.ps1', '.py', '.r', '.rb', '.rs',
    '.sass', '.scala', '.scss', '.sh', '.sol', '.sql', '.svelte', '.swift',
    '.tf', '.toml', '.ts', '.tsx', '.txt', '.vue', '.xml', '.yaml', '.yml', '.zig',
}
DEFAULT_NAMES = {
    'dockerfile', 'makefile', 'rakefile', 'gemfile', 'procfile', 'brewfile',
    'justfile', 'cmakelists.txt', 'go.mod', 'go.sum', 'cargo.toml', 'cargo.lock',
    'package.json', 'pyproject.toml', 'setup.py', 'setup.cfg', 'requirements.txt',
    '.gitignore', '.dockerignore', '.env.example',
}
SKIP_PARTS = {
    '.git', '.hg', '.svn', '.idea', '.vscode', '__pycache__', 'node_modules',
    'vendor', 'dist', 'build', 'target', 'coverage', '.next', '.nuxt', '.venv',
    'venv', 'env', '.tox', '.mypy_cache', '.pytest_cache', '.ruff_cache',
}
SKIP_SUFFIXES = {
    '.png', '.jpg', '.jpeg', '.gif', '.webp', '.ico', '.pdf', '.zip', '.gz',
    '.bz2', '.xz', '.7z', '.tar', '.woff', '.woff2', '.ttf', '.otf', '.eot',
    '.mp3', '.mp4', '.mov', '.avi', '.webm', '.class', '.jar', '.pyc', '.o',
    '.a', '.so', '.dylib', '.dll', '.exe', '.wasm', '.bin', '.lock',
}


class GitHubError(ValueError):
    """A GitHub URL or download could not be used as PageGuide source."""


def _token():
    return os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN') or ''


def _headers(raw=False):
    accept = 'application/vnd.github.raw+json' if raw else 'application/vnd.github+json'
    headers = {'User-Agent': 'pageguide', 'Accept': accept}
    token = _token()
    if token:
        headers['Authorization'] = 'Bearer ' + token
    return headers


def _request(url, raw=False):
    request = urllib.request.Request(url, headers=_headers(raw=raw))
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise GitHubError('GitHub source not found. Check the repository, ref and path.') from None
        if exc.code in (401, 403):
            raise GitHubError(
                'GitHub refused the request. A private repository or API rate limit '
                'may require GITHUB_TOKEN or GH_TOKEN.') from None
        if exc.code == 422:
            raise GitHubError('GitHub rejected the repository or ref (422).') from None
        raise GitHubError(f'GitHub request failed with HTTP {exc.code}.') from None
    except urllib.error.URLError as exc:
        raise GitHubError('GitHub is unreachable: ' + str(exc.reason)) from None


def _json(url):
    try:
        return json.loads(_request(url).decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GitHubError('GitHub returned an unreadable API response.') from None


def _quote_ref(ref):
    return urllib.parse.quote(ref, safe='')


def _quote_path(path):
    return urllib.parse.quote(path, safe='/')


def parse_line_fragment(fragment):
    match = LINE_RE.fullmatch(fragment or '')
    if not match:
        return None
    start = int(match.group(1))
    end = int(match.group(2) or start)
    return dict(start_line=start, end_line=max(start, end))


def parse_github_url(url):
    """Return owner, repo, ref, kind, path and an optional line range."""
    if not isinstance(url, str) or not url.strip():
        raise GitHubError('Provide a GitHub URL.')
    parts = urllib.parse.urlsplit(url.strip())
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise GitHubError('Provide an http(s) github.com URL.')
    if parts.username or parts.password:
        raise GitHubError('GitHub URLs must not contain embedded credentials.')
    host = parts.hostname.lower()
    pieces = [piece for piece in parts.path.split('/') if piece]
    line = parse_line_fragment(parts.fragment)
    if host == 'raw.githubusercontent.com':
        if len(pieces) < 4:
            raise GitHubError('Raw GitHub URLs need /owner/repo/ref/path.')
        owner, repo, ref = pieces[0], pieces[1], pieces[2]
        path = '/'.join(pieces[3:])
        return dict(owner=owner, repo=repo[:-4] if repo.endswith('.git') else repo,
                    ref=ref, kind='blob', path=path, line=line, url=url)
    if host not in ('github.com', 'www.github.com'):
        raise GitHubError('Only github.com and raw.githubusercontent.com URLs are supported.')
    if len(pieces) < 2:
        raise GitHubError('A GitHub URL needs an owner and repository.')
    owner, repo = pieces[0], pieces[1]
    if repo.endswith('.git'):
        repo = repo[:-4]
    rest = pieces[2:]
    if not rest:
        return dict(owner=owner, repo=repo, ref=None, kind='repo',
                    path='', line=None, url=url)
    action = rest[0]
    if action in ('blob', 'raw'):
        if len(rest) < 3:
            raise GitHubError('A GitHub blob URL needs a ref and file path.')
        return dict(owner=owner, repo=repo, ref=rest[1], kind='blob',
                    path='/'.join(rest[2:]), line=line, url=url)
    if action == 'tree':
        if len(rest) < 2:
            raise GitHubError('A GitHub tree URL needs a ref.')
        return dict(owner=owner, repo=repo, ref=rest[1], kind='tree',
                    path='/'.join(rest[2:]), line=None, url=url)
    raise GitHubError('Unsupported GitHub URL. Use a repository, blob, tree or raw file URL.')


def _relative_path(path, source):
    """Reject absolute paths, traversal and filesystem-specific separators."""
    if not path or '\\' in path:
        raise GitHubError('Invalid GitHub file path: ' + repr(path))
    value = PurePosixPath(path)
    if value.is_absolute() or any(part in ('', '.', '..') for part in path.split('/')):
        raise GitHubError('Unsafe GitHub file path: ' + path)
    return str(value)


def _default_include(path):
    name = path.rsplit('/', 1)[-1].lower()
    suffix = PurePosixPath(name).suffix.lower()
    return name in DEFAULT_NAMES or suffix in DEFAULT_EXTENSIONS


def _matches(path, patterns):
    name = path.rsplit('/', 1)[-1]
    return any(fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(name, pattern)
               for pattern in patterns)


def _should_skip(path):
    parts = path.split('/')
    if any(part in SKIP_PARTS or part.startswith('.') and part not in ('.gitignore', '.dockerignore', '.env.example')
           for part in parts[:-1]):
        return True
    return PurePosixPath(path).suffix.lower() in SKIP_SUFFIXES


def _repo_meta(owner, repo):
    data = _json(f'{API}/repos/{_quote_ref(owner)}/{_quote_ref(repo)}')
    return dict(default_branch=data.get('default_branch') or 'main',
                html_url=data.get('html_url') or f'https://github.com/{owner}/{repo}')


def _resolve_commit(owner, repo, ref):
    data = _json(f'{API}/repos/{_quote_ref(owner)}/{_quote_ref(repo)}/commits/{_quote_ref(ref)}')
    sha = data.get('sha')
    if not isinstance(sha, str) or not re.fullmatch(r'[0-9a-f]{7,64}', sha):
        raise GitHubError('GitHub did not return a usable commit for ' + ref + '.')
    return sha


def _decode_source(raw, path):
    if b'\x00' in raw[:8192]:
        return None
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return None


def _fetch_file(owner, repo, commit, path):
    url = f'{RAW}/{_quote_ref(owner)}/{_quote_ref(repo)}/{commit}/{_quote_path(path)}'
    raw = _request(url, raw=True)
    source = _decode_source(raw, path)
    if source is None:
        raise GitHubError('GitHub file is binary or not UTF-8 text: ' + path)
    return source


def _tree_files(owner, repo, commit, prefix):
    data = _json(f'{API}/repos/{_quote_ref(owner)}/{_quote_ref(repo)}/git/trees/{commit}?recursive=1')
    entries = data.get('tree')
    if not isinstance(entries, list):
        raise GitHubError('GitHub did not return a repository tree.')
    files = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get('type') != 'blob':
            continue
        path = entry.get('path')
        if not isinstance(path, str):
            continue
        if prefix and path != prefix and not path.startswith(prefix.rstrip('/') + '/'):
            continue
        files.append(path)
    return files, bool(data.get('truncated'))


def fetch(url, include=None, exclude=None, max_files=MAX_FILES, ref=None):
    """Download a blob, tree or repository and return files with metadata.

    Each returned file has ``path``, ``source``, ``source_url`` and ``raw_url``.
    ``source_url`` points at the immutable commit so later edits do not move
    PageGuide line anchors.
    """
    parsed = parse_github_url(url)
    owner, repo = parsed['owner'], parsed['repo']
    include = list(include or [])
    exclude = list(exclude or [])
    meta = _repo_meta(owner, repo)
    selected_ref = ref or parsed['ref'] or meta['default_branch']
    commit = _resolve_commit(owner, repo, selected_ref)
    kind = parsed['kind']
    if kind == 'blob':
        paths = [_relative_path(parsed['path'], kind)]
    else:
        candidates, truncated = _tree_files(owner, repo, commit, parsed.get('path') or '')
        paths = []
        for path in sorted(candidates):
            try:
                clean_path = _relative_path(path, kind)
            except GitHubError:
                continue
            if _should_skip(clean_path):
                continue
            if include and not _matches(clean_path, include):
                continue
            if exclude and _matches(clean_path, exclude):
                continue
            if not include and not _default_include(clean_path):
                continue
            paths.append(clean_path)
        if truncated:
            raise GitHubError('GitHub truncated the repository tree at this ref. '
                              'Use a tree URL for a smaller directory or pass --include.')
    if not paths:
        raise GitHubError('No text source files matched this GitHub URL.')
    if len(paths) > max_files:
        raise GitHubError(f'GitHub selection has {len(paths)} files; the workspace limit is '
                          f'{max_files}. Narrow it with --include or a tree URL.')
    files, total = [], 0
    for path in paths:
        source = _fetch_file(owner, repo, commit, path)
        size = len(source.encode('utf-8'))
        if size > MAX_FILE_BYTES:
            raise GitHubError(f'GitHub file exceeds the 10 MiB source limit: {path}')
        total += size
        if total > MAX_TOTAL_BYTES:
            raise GitHubError('GitHub selection exceeds the 40 MiB workspace source limit.')
        files.append(dict(
            path=path, source=source, bytes=size, lines=len(source.splitlines()) or 1,
            source_url=f'https://github.com/{owner}/{repo}/blob/{commit}/{_quote_path(path)}',
            raw_url=f'{RAW}/{owner}/{repo}/{commit}/{_quote_path(path)}'))
    return dict(
        kind='github-source', version=1, owner=owner, repo=repo,
        ref=selected_ref, commit=commit, url=meta['html_url'],
        requested_url=url, line=parsed.get('line'), files=files)


def write_mirror(url, output, include=None, exclude=None, max_files=MAX_FILES, ref=None):
    """Write source files and ``github.json`` below ``output``; return metadata."""
    result = fetch(url, include=include, exclude=exclude, max_files=max_files, ref=ref)
    destination = Path(output).resolve()
    created_for_fetch = not destination.exists()
    sources = destination / 'sources'
    sources.mkdir(parents=True, exist_ok=True)
    written = []
    for item in result['files']:
        target = (sources / item['path']).resolve()
        try:
            target.relative_to(sources)
        except ValueError:
            raise GitHubError('GitHub path escapes the mirror: ' + item['path']) from None
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('w', encoding='utf-8', newline='') as handle:
            handle.write(item['source'])
        written.append({key: value for key, value in item.items() if key != 'source'})
    result = dict(result, files=written)
    manifest = destination / 'github.json'
    with manifest.open('w', encoding='utf-8', newline='') as handle:
        handle.write(json.dumps(result, ensure_ascii=True, indent=2) + '\n')
    if created_for_fetch:
        marker = dict(kind='pageguide-github-mirror', version=1,
                      requested_url=result['requested_url'], commit=result['commit'])
        (destination / MIRROR_MARKER).write_text(
            json.dumps(marker, ensure_ascii=True, indent=2) + '\n', encoding='utf-8')
    return result


def cleanup_workspace_mirror(manifest_path):
    """Remove a fetch-created mirror after its workspace snapshot was saved.

    Cleanup is deliberately refused unless the workspace root is ``sources/``
    below a directory carrying both GitHub metadata and the marker written when
    ``write_mirror`` created that directory. Existing output directories never
    receive the marker and therefore cannot be removed by this helper.
    """
    manifest_path = Path(manifest_path).resolve()
    plan = json.loads(manifest_path.read_text(encoding='utf-8'))
    root_value = plan.get('root')
    if not isinstance(root_value, str) or not root_value:
        raise GitHubError('Workspace manifest has no GitHub mirror root to clean up.')
    root = Path(root_value)
    if not root.is_absolute():
        root = manifest_path.parent / root
    root = root.resolve()
    task_dir = root.parent
    if root.name != 'sources' or task_dir == task_dir.parent:
        raise GitHubError('Cleanup requires a workspace rooted at a GitHub mirror sources directory.')
    metadata_path = task_dir / 'github.json'
    marker_path = task_dir / MIRROR_MARKER
    if not metadata_path.is_file() or not marker_path.is_file():
        raise GitHubError('Refusing cleanup: this directory was not created as a temporary PageGuide GitHub mirror.')
    metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    marker = json.loads(marker_path.read_text(encoding='utf-8'))
    if (metadata.get('kind') != 'github-source'
            or marker.get('kind') != 'pageguide-github-mirror'
            or marker.get('commit') != metadata.get('commit')
            or marker.get('requested_url') != metadata.get('requested_url')):
        raise GitHubError('Refusing cleanup: GitHub mirror marker does not match its metadata.')
    shutil.rmtree(task_dir)
    return task_dir

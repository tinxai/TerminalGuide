"""Explicit multi-file source snapshots and source-linked explanation graphs."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
from urllib.parse import urlsplit

import pageguide as pg

MAX_FILES = 64
MAX_STEPS = 256
MAX_EDGES = 1024
MAX_WORKSPACE_BYTES = 40 * 1024 * 1024
ID = re.compile(r'[A-Za-z0-9_-]{1,80}\Z')
NODE_KINDS = ('process', 'service', 'database', 'tool', 'input', 'output')


def text(value, field):
    if not isinstance(value, str) or not value.strip() or pg.clean(value) != value:
        raise ValueError(f'Workspace {field} must be nonempty text without terminal controls.')
    return value


def relative_path(value):
    text(value, 'file path')
    path = PurePosixPath(value)
    if path.is_absolute() or '\\' in value or any(p in ('', '.', '..') for p in value.split('/')):
        raise ValueError('Workspace file paths must be relative paths inside the root.')
    return value


def identifier(value, field):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f'Workspace {field} must use 1–80 letters, digits, underscores or hyphens.')
    return value


def source_url(value):
    """Validate an optional remote blob URL used for line-addressable links."""
    if value in (None, ''):
        return ''
    if not isinstance(value, str) or pg.clean(value) != value:
        raise ValueError('Workspace file source URL must be plain text.')
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        raise ValueError('Workspace file source URL must be an http(s) URL.')
    if parsed.username or parsed.password:
        raise ValueError('Workspace file source URL must not contain credentials.')
    if parsed.fragment:
        raise ValueError('Workspace file source URL must not include a line fragment.')
    return value


def notes_for_file(value, lines):
    if not isinstance(value, list):
        raise ValueError('Workspace annotations must be an array.')
    result, seen = [], set()
    for number, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise ValueError('Workspace annotation must be an object.')
        anchor = identifier(item.get('id', f'a{number}'), 'annotation id')
        if anchor in seen:
            raise ValueError('Duplicate workspace annotation id: ' + anchor)
        seen.add(anchor)
        # New repository explanations must carry actual, checked source quotes.
        if not isinstance(item.get('quote'), str) or not item['quote']:
            raise ValueError('Workspace annotations require an exact nonempty quote.')
        note = pg.validate_notes([item], lines)[0]
        result.append(dict(note, id=anchor))
    return sorted(result, key=lambda a: a['start_line'])


def validate_workspace(value):
    """Validate embedded files only; opening a citation never rereads the repo."""
    if not isinstance(value, dict) or value.get('kind') != 'workspace':
        raise ValueError('Invalid workspace document.')
    title = text(value.get('title'), 'title')
    root = text(value.get('root'), 'root')
    files = value.get('files')
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise ValueError(f'Workspace requires 1–{MAX_FILES} explicitly selected files.')
    normalized, paths, total = [], set(), 0
    for item in files:
        if not isinstance(item, dict):
            raise ValueError('Workspace file must be an object.')
        path = relative_path(item.get('path'))
        if path in paths:
            raise ValueError('Duplicate workspace file: ' + path)
        paths.add(path)
        source = item.get('source')
        if not isinstance(source, str) or pg.clean(source) != source:
            raise ValueError('Invalid workspace source text: ' + path)
        size = len(source.encode('utf-8'))
        total += size
        if size > pg.MAX_BYTES or total > MAX_WORKSPACE_BYTES:
            raise ValueError('Workspace exceeds its source size limit.')
        digest = hashlib.sha256(source.encode('utf-8')).hexdigest()
        if item.get('sha256') != digest:
            raise ValueError('Workspace file hash mismatch: ' + path)
        lines = pg.source_lines(source)
        annotations = notes_for_file(item.get('annotations', []), lines)
        normalized.append(dict(path=path, source=source, lines=lines, sha256=digest,
                               title=PurePosixPath(path).name, annotations=annotations,
                               source_url=source_url(item.get('source_url'))))
    by_path = {f['path']: f for f in normalized}
    flow = value.get('flow', [])
    edges = value.get('edges', [])
    if not isinstance(flow, list) or len(flow) > MAX_STEPS:
        raise ValueError('Invalid workspace flow steps.')
    if not isinstance(edges, list) or len(edges) > MAX_EDGES:
        raise ValueError('Invalid workspace flow edges.')
    steps, step_ids = [], set()
    for item in flow:
        if not isinstance(item, dict):
            raise ValueError('Workspace flow step must be an object.')
        key = identifier(item.get('id'), 'step id')
        if key in step_ids:
            raise ValueError('Duplicate workspace flow step: ' + key)
        step_ids.add(key)
        path = relative_path(item.get('file'))
        anchor = identifier(item.get('annotation'), 'step annotation')
        if path not in by_path or anchor not in {a['id'] for a in by_path[path]['annotations']}:
            raise ValueError('Flow step must reference an existing file annotation: ' + key)
        kind = item.get('kind', 'process')
        if kind not in NODE_KINDS:
            raise ValueError('Workspace node kind must be one of: ' + ', '.join(NODE_KINDS))
        group = item.get('group', '')
        if group:
            group = text(group, 'step group')
        label = text(item.get('label'), 'step label')
        short_label = item.get('short_label', '')
        if short_label:
            short_label = text(short_label, 'step short label')
        steps.append(dict(id=key, label=label, short_label=short_label, file=path,
                          annotation=anchor, kind=kind, group=group))
    links = []
    for item in edges:
        if (not isinstance(item, dict) or not isinstance(item.get('from'), str)
                or not isinstance(item.get('to'), str) or item['from'] not in step_ids or item['to'] not in step_ids):
            raise ValueError('Flow edge references a missing step.')
        style = item.get('style', 'solid')
        if style not in ('solid', 'dashed'):
            raise ValueError('Workspace edge style must be solid or dashed.')
        links.append({'from': item['from'], 'to': item['to'],
                      'label': text(item.get('label'), 'edge label'), 'style': style})
    # Rebuild the citation index rather than trusting saved, redundant indices.
    annotations = []
    for file_index, file in enumerate(normalized):
        for local_index, note in enumerate(file['annotations']):
            annotations.append(dict(note, file_index=file_index, local_index=local_index, file=file['path']))
    if not annotations:
        raise ValueError('Workspace requires at least one source annotation.')
    view = value.get('view', 'code')
    if view not in ('code', 'diagram'):
        raise ValueError('Workspace view must be code or diagram.')
    return dict(kind='workspace', title=title, root=root, path=root, files=normalized, view=view,
                flow=steps, edges=links,
                annotations=annotations)


def build_workspace(manifest_path):
    manifest_path = Path(manifest_path).resolve()
    with manifest_path.open('rb') as stream:
        raw = stream.read(pg.MAX_BYTES + 1)
    if len(raw) > pg.MAX_BYTES:
        raise ValueError('Workspace manifest exceeds 10 MiB.')
    plan = json.loads(raw)
    if not isinstance(plan, dict) or plan.get('version') != 1:
        raise ValueError('Workspace manifest requires version 1.')
    root_value = text(plan.get('root', '.'), 'root')
    root = (manifest_path.parent / root_value).resolve()
    if not root.is_dir():
        raise ValueError('Workspace root must be an existing directory.')
    selected = plan.get('files')
    if not isinstance(selected, list) or not 1 <= len(selected) <= MAX_FILES:
        raise ValueError(f'Workspace requires 1–{MAX_FILES} explicitly selected files.')
    files, total = [], 0
    for item in selected:
        if not isinstance(item, dict):
            raise ValueError('Workspace file must be an object.')
        relative = relative_path(item.get('path'))
        path = (root / relative).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            raise ValueError('Workspace symlink escapes the selected root: ' + relative) from None
        if not path.is_file():
            raise ValueError('Workspace source must be a regular file: ' + relative)
        source = pg.read_source(str(path))
        total += len(source.encode('utf-8'))
        if total > MAX_WORKSPACE_BYTES:
            raise ValueError('Workspace source exceeds 40 MiB.')
        files.append(dict(path=relative, source=source, sha256=hashlib.sha256(source.encode()).hexdigest(),
                          source_url=item.get('source_url'), annotations=item.get('annotations', [])))
    return validate_workspace(dict(kind='workspace', title=plan.get('title', root.name), root=str(root),
                                   files=files, flow=plan.get('flow', []), edges=plan.get('edges', []),
                                   view=plan.get('view', 'code')))


def source_link(doc, file, start_line, end_line=None, root_dir=None):
    """Return a GitHub blob anchor or a local file link for a source region."""
    url = file.get('source_url')
    if url:
        last = end_line or start_line
        anchor = f'L{start_line}' + (f'-L{last}' if last != start_line else '')
        return url + '#' + anchor
    root = root_dir or doc.get('root') or '.'
    abspath = os.path.join(os.path.abspath(root), file['path'])
    return f'file://{abspath}:{start_line}'


def resolve_step(doc, step_index):
    step = doc['flow'][step_index]
    fi = next(i for i, f in enumerate(doc['files']) if f['path'] == step['file'])
    ai = next(i for i, a in enumerate(doc['files'][fi]['annotations']) if a['id'] == step['annotation'])
    return fi, ai


def selected_document(doc, index):
    anchor = doc['annotations'][index]
    file = doc['files'][anchor['file_index']]
    return dict(file, captured_at=doc['captured_at']), anchor['local_index']


def tree_rows(doc):
    """Only include explicit snapshot files, with stable hierarchy and indices."""
    tree = {}
    for index, file in enumerate(doc['files']):
        node = tree
        parts = file['path'].split('/')
        for part in parts[:-1]:
            node = node.setdefault(part + '/', {})
        node[parts[-1]] = index
    rows = []
    def walk(node, depth):
        for label in sorted(node, key=lambda k: (not k.endswith('/'), k)):
            value = node[label]
            rows.append(dict(label='  ' * depth + label, file_index=None if isinstance(value, dict) else value))
            if isinstance(value, dict):
                walk(value, depth + 1)
    walk(tree, 0)
    return rows

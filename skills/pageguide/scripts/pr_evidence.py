#!/usr/bin/env python3
"""Local, commit-pinned PR diff evidence. Never executes tests or uploads artifacts."""
import argparse
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import subprocess
import sys
import textwrap

MAX_PATCH = 2 * 1024 * 1024


def git(root, *args):
    result = subprocess.run(['git', '-C', str(root), *args], capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode('utf-8', errors='replace').strip())
    return result.stdout


def commit(root, ref):
    return git(root, 'rev-parse', '--verify', '--end-of-options', ref + '^{commit}').decode().strip()


def changes(root, base, head):
    """Use NUL-delimited names: spaces, tabs and newlines are not separators."""
    fields = git(root, 'diff', '--name-status', '-z', '--find-renames', base, head, '--').split(b'\0')
    result = []
    i = 0
    while i < len(fields) and fields[i]:
        status = fields[i].decode('ascii')
        old = fields[i + 1].decode('utf-8', errors='surrogateescape')
        i += 2
        path = old
        if status[0] in 'RC':
            path = fields[i].decode('utf-8', errors='surrogateescape')
            i += 1
        patch = git(root, '--literal-pathspecs', 'diff', '--no-ext-diff', '--no-textconv',
                    '--no-color', '--find-renames', '--unified=3', base, head, '--',
                    *dict.fromkeys([old, path]))
        if len(patch) > MAX_PATCH:
            raise ValueError(f'Patch exceeds 2 MiB: {path!r}; no partial report was generated.')
        result.append(dict(path=path, old_path=old, status=status,
                           patch=patch.decode('utf-8', errors='replace'),
                           patch_sha256=hashlib.sha256(patch).hexdigest()))
    return result


def code_images(patch, output, prefix):
    """Render every diff line, paginated and wrapped, with an arrow at each change."""
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype('DejaVuSansMono.ttf', 15)
    except OSError:
        font = ImageFont.load_default()
    rows = []
    for number, line in enumerate(patch.splitlines() or ['No textual diff.'], 1):
        parts = textwrap.wrap(line.expandtabs(4), width=105, replace_whitespace=False,
                              drop_whitespace=False) or ['']
        for index, part in enumerate(parts):
            rows.append((number if index == 0 else '', part, line[:1]))
    paths = []
    for page, start in enumerate(range(0, len(rows), 48), 1):
        chunk = rows[start:start + 48]
        image = Image.new('RGB', (1150, 70 + 23 * len(chunk)), '#0f172a')
        draw = ImageDraw.Draw(image)
        draw.text((24, 15), f'CODE DIFF EVIDENCE / {prefix} / page {page}', font=font, fill='#fbbf24')
        for index, (number, text, kind) in enumerate(chunk):
            y = 52 + index * 23
            color = '#86efac' if kind == '+' else '#fca5a5' if kind == '-' else '#cbd5e1'
            draw.text((42, y), f'{str(number):>4}  {text}', font=font, fill=color)
            if kind in ('+', '-'):
                draw.line((8, y + 9, 31, y + 9), fill='#fb923c', width=3)
                draw.polygon([(31, y + 9), (23, y + 3), (23, y + 15)], fill='#fb923c')
        relative = f'{prefix}-{page}.png'
        image.save(output / relative)
        paths.append(relative)
    return paths


def attachments_for(path, head, changed_paths):
    if not path:
        return []
    source = Path(path).resolve()
    data = json.loads(source.read_text())
    if data.get('head_sha') != head:
        raise ValueError('Attachment head_sha must equal the resolved head commit (stale evidence refused).')
    items = data.get('items')
    if not isinstance(items, list):
        raise ValueError('Attachment items must be a list.')
    for item in items:
        if item.get('path') not in changed_paths:
            raise ValueError('Attachment path is not in the changed-file list.')
        if item.get('kind') not in ('app-screenshot', 'real-overlay'):
            raise ValueError('Attachment kind must be app-screenshot or real-overlay.')
        if not isinstance(item.get('note'), str) or not item['note'].strip():
            raise ValueError('Each attachment needs a note explaining its observation/limitations.')
        image = (source.parent / item['image']).resolve()
        if not image.is_file() or image.stat().st_size > 20 * 1024 * 1024:
            raise ValueError('Attachment must be an existing image of at most 20 MiB.')
        item['image'] = str(image)
    return items


def app_image(item, output, name):
    from PIL import Image, ImageDraw
    image = Image.open(item['image'])
    if image.width * image.height > 40_000_000:
        image.close()
        raise ValueError('Attachment exceeds 40 million pixels.')
    image.load()
    image = image.convert('RGB')
    original = output / (name + '-original.png')
    image.save(original)
    region = item.get('region')
    if region is not None:
        if item['kind'] == 'real-overlay':
            raise ValueError('Real overlays must be preserved without a synthetic redraw; omit region.')
        if (not isinstance(region, list) or len(region) != 4
                or any(type(value) is not int for value in region)):
            raise ValueError('region must be integer pixel [x, y, width, height].')
        x, y, width, height = region
        if not (0 <= x < image.width and 0 <= y < image.height and width > 0 and height > 0
                and x + width <= image.width and y + height <= image.height):
            raise ValueError('Attachment region lies outside the image.')
        draw = ImageDraw.Draw(image)
        draw.rectangle((x, y, x + width - 1, y + height - 1), outline='#fb923c', width=4)
        end = (x + width // 2, y)
        start = (max(0, end[0] - 65), max(0, y - 50))
        draw.line((start, end), fill='#fb923c', width=5)
        draw.polygon([end, (end[0] - 13, max(0, end[1] - 6)),
                      (end[0] - 4, max(0, end[1] - 15))], fill='#fb923c')
    rendered = output / (name + '.png')
    image.save(rendered)
    return dict(image=rendered.name, original=original.name,
                sha256=hashlib.sha256(rendered.read_bytes()).hexdigest())


def build(repo, base, head, output, attachments=None):
    from herdr_integration import save_snapshot
    from pageguide import make_document
    root = Path(git(repo, 'rev-parse', '--show-toplevel').decode().strip())
    base_sha, head_sha = commit(root, base), commit(root, head)
    merge_base = git(root, 'merge-base', base_sha, head_sha).decode().strip()
    files = changes(root, merge_base, head_sha)
    if not files:
        raise ValueError('No committed changes between merge base and head. Commit your changes first.')
    supplied = attachments_for(attachments, head_sha, {item['path'] for item in files})
    output = Path(output).resolve()
    # Never overwrite a previous capture or allow accidental writes over source files.
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = dict(version=1, kind='pr-evidence', repo=str(root), base_sha=base_sha,
                    merge_base_sha=merge_base, head_sha=head_sha,
                    captured_at=datetime.now(timezone.utc).isoformat(),
                    dirty_worktree=bool(git(root, 'status', '--porcelain')),
                    scope='Committed merge-base..head only; no tests or app actions executed.', files=files)
    cards = []
    for index, item in enumerate(files, 1):
        prefix = f'change-{index:03}'
        patch_path = output / (prefix + '.diff')
        patch_path.write_text(item['patch'], encoding='utf-8')
        item['patch_file'] = patch_path.name
        item['code_images'] = code_images(item['patch'], output, prefix)
        doc = make_document(str(patch_path), title=f"PR change: {item['path']}")
        doc['annotations'] = [dict(start_line=1, end_line=len(doc['lines']), kind='evidence',
                                   label=f"{item['status']} {item['path']}",
                                   note=f'Committed diff {merge_base[:12]}..{head_sha[:12]}; not proof of runtime behavior.')]
        item['code_citations'] = save_snapshot(doc)
        item['screenshot_citations'] = [save_snapshot(doc, screenshot=str(output / image))[0]
                                       for image in item['code_images']]
        item['behavior_status'] = 'not-tested'
        item['attachments'] = []
        for number, attached in enumerate(supplied):
            if attached['path'] != item['path']:
                continue
            visual = app_image(attached, output, f'{prefix}-app-{number}')
            visual.update(kind=attached['kind'], note=attached['note'],
                          provenance='User-supplied; commit binding asserted by caller, not independently verified.')
            app_doc = dict(doc, annotations=[dict(doc['annotations'][0],
                           label=attached['kind'] + ': ' + item['path'], note=attached['note'])])
            visual['citations'] = save_snapshot(app_doc, screenshot=str(output / visual['image']),
                                                original_screenshot=str(output / visual['original']))
            item['attachments'].append(visual)
            item['behavior_status'] = 'supplied-capture-not-verified'
        images = ''.join(f'<a href="{image}"><img loading="lazy" src="{image}" alt="Code diff page"></a>'
                         for image in item['code_images'])
        for attached in item['attachments']:
            images += (f'<p>{html.escape(attached["kind"] + ": " + attached["note"])}</p>'
                       f'<img loading="lazy" src="{attached["image"]}" alt="Supplied app evidence">')
        cards.append(f'<section><h2>{html.escape(item["status"] + " " + item["path"])}</h2>'
                     f'<p>Code: captured · Behavior: {item["behavior_status"]}</p>'
                     f'<a href="{patch_path.name}">Full source diff</a> · '
                     f'<a href="{item["code_citations"][0]["url"]}">PageGuide citation</a>{images}</section>')
    # Reuse the existing evidence-collection viewer rather than inventing a PR viewer.
    from collection_model import build_collection
    entries = []
    for item in files:
        sources = list(item['screenshot_citations'])
        for attached in item['attachments']:
            sources.extend(attached['citations'])
        for page, citation in enumerate(sources, 1):
            entries.append(dict(id=f'evidence-{len(entries) + 1}', citation=citation['url'],
                                label=f'{item["path"]} / evidence {page}',
                                claim=f'{item["status"]} {item["path"]}: code diff captured; '
                                      f'behavior {item["behavior_status"]}.'))
    manifest['walkthrough_citations'] = []
    for start in range(0, len(entries), 32):
        batch = entries[start:start + 32]
        plan = dict(version=1, title=f'PR evidence {head_sha[:12]} / part {start // 32 + 1}',
                    items=[{k: v for k, v in entry.items() if k != 'claim'} for entry in batch],
                    answer=[dict(text=entry['claim'], evidence=[entry['id']]) for entry in batch])
        plan_path = output / f'collection-{start // 32 + 1}.json'
        plan_path.write_text(json.dumps(plan, ensure_ascii=True))
        manifest['walkthrough_citations'].append(save_snapshot(build_collection(plan_path))[0])
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=True) + '\n')
    (output / 'index.html').write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>PageGuide PR evidence</title>'
        '<style>body{background:#020617;color:#e2e8f0;font:16px system-ui;max-width:1160px;margin:40px auto;padding:16px}'
        'a{color:#fbbf24}section{background:#0f172a;padding:20px;margin:24px 0;border-radius:12px}'
        'img{display:block;max-width:100%;margin:16px 0}h2{overflow-wrap:anywhere}</style>'
        f'<h1>PageGuide · PR change evidence</h1><p>{len(files)} changed files · '
        f'{merge_base[:12]} → {head_sha[:12]}</p><p>{html.escape(manifest["scope"])}</p>'
        '<p>Orange arrows in code images are generated annotations, not live desktop overlays. '
        'App captures are labelled separately. Uncommitted changes are excluded.</p>' + ''.join(cards) + '</html>')
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='.')
    parser.add_argument('--base', default='origin/main')
    parser.add_argument('--head', default='HEAD')
    parser.add_argument('--output', required=True, help='New directory; existing directories are refused')
    parser.add_argument('--attachments', help='Explicit local capture manifest JSON')
    args = parser.parse_args(argv)
    try:
        result = build(args.repo, args.base, args.head, args.output, args.attachments)
    except (ValueError, OSError, KeyError, ImportError) as error:
        print(f'pageguide pr: {error}', file=sys.stderr)
        print('Code image rendering requires Pillow: python3 -m pip install Pillow', file=sys.stderr)
        return 1
    print(f'PR evidence: {len(result["files"])} changed files, head {result["head_sha"][:12]}')
    print(f'Preview: {(Path(args.output).resolve() / "index.html").as_uri()}')
    for citation in result['walkthrough_citations']:
        print('Walkthrough:', citation['url'])
    for item in result['files']:
        print(f'  {item["status"]} {item["path"]} [behavior: {item["behavior_status"]}]')
        print('   ', item['code_citations'][0]['url'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

#!/usr/bin/env python3
"""Local, commit-pinned PR diff evidence. Never executes tests or uploads artifacts."""
import argparse
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid
from pr_render import code_images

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


def attachments_for(path, head, changed_paths):
    if not path:
        return []
    source = Path(path).resolve()
    data = json.loads(source.read_text())
    if not isinstance(data, dict):
        raise ValueError('Attachment manifest must be a JSON object.')
    if data.get('head_sha') != head:
        raise ValueError('Attachment head_sha must equal the resolved head commit (stale evidence refused).')
    items = data.get('items')
    if not isinstance(items, list):
        raise ValueError('Attachment items must be a list.')
    for item in items:
        if not isinstance(item, dict):
            raise ValueError('Each attachment must be an object.')
        if item.get('path') not in changed_paths:
            raise ValueError('Attachment path is not in the changed-file list.')
        if item.get('kind') not in ('app-screenshot', 'real-overlay', 'diagram', 'pdf-page'):
            raise ValueError('Unknown attachment kind; use app-screenshot, real-overlay, diagram, or pdf-page.')
        if not isinstance(item.get('note'), str) or not item['note'].strip():
            raise ValueError('Each attachment needs a note explaining its observation/limitations.')
        if 'version' in item and item['version'] not in ('base', 'head'):
            raise ValueError('Attachment version must be base or head.')
        if item['kind'] == 'app-screenshot' and 'version' in item:
            if not item.get('region') or not isinstance(item.get('ui_label'), str) or not item['ui_label'].strip():
                raise ValueError('Paired UI captures require a pixel region and a nonempty ui_label.')
        if item['kind'] == 'diagram':
            item['workspace'] = str((source.parent / item['workspace']).resolve())
        elif item['kind'] == 'pdf-page':
            if item.get('version', 'head') not in ('head', 'base'):
                raise ValueError('PDF version must be head or base (the PR merge base).')
            if 'pdf' in item:
                item['pdf'] = str((source.parent / item['pdf']).resolve())
        else:
            image = (source.parent / item['image']).resolve()
            if not image.is_file() or image.stat().st_size > 20 * 1024 * 1024:
                raise ValueError('Attachment must be an existing image of at most 20 MiB.')
            item['image'] = str(image)
    return items


def code_notes(path, changed_paths):
    if not path:
        return {}
    notes = json.loads(Path(path).read_text()).get('code_notes', {})
    if not isinstance(notes, dict) or any(
            key not in changed_paths or not isinstance(value, str) or not value.strip()
            or len(value) > 280 for key, value in notes.items()):
        raise ValueError('code_notes must map changed paths to nonempty notes of at most 280 characters.')
    return notes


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
        if item['kind'] == 'app-screenshot' and 'version' in item:
            from pr_callout import pdf_panel
            visual = pdf_panel(original, original, region, item['version'], item['ui_label'],
                               output, name, label=item.get('callout_label'), subject='APP / WEBSITE UI')
            visual.update(version=item['version'], ui_label=item['ui_label'],
                          source_sha256=hashlib.sha256(image.tobytes()).hexdigest())
            return visual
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


def build(repo, base, head, output, attachments=None, progress=None, *, triage=None,
          stakeholder_requirements=None, assessor=None, max_code_previews=3, full_code=False, refresh=False):
    from evidence_index import batch_origin
    if progress:
        progress('Reading Git metadata and snapshot provenance (once for this report)...')
    root = Path(git(repo, 'rev-parse', '--show-toplevel').decode().strip())
    with batch_origin(root):
        return _build(root, base, head, output, attachments, progress, triage=triage,
                      stakeholder_requirements=stakeholder_requirements, assessor=assessor,
                      max_code_previews=max_code_previews, full_code=full_code, refresh=refresh)


def _build(repo, base, head, output, attachments=None, progress=None, *, triage=None,
           stakeholder_requirements=None, assessor=None, max_code_previews=3, full_code=False, refresh=False):
    from herdr_integration import save_snapshot
    from pageguide import make_document
    root = Path(git(repo, 'rev-parse', '--show-toplevel').decode().strip())
    base_sha, head_sha = commit(root, base), commit(root, head)
    merge_base = git(root, 'merge-base', base_sha, head_sha).decode().strip()
    files = changes(root, merge_base, head_sha)
    if not files:
        raise ValueError('No committed changes between merge base and head. Commit your changes first.')
    changed_paths = {item['path'] for item in files}
    supplied = attachments_for(attachments, head_sha, changed_paths)
    notes = code_notes(attachments, changed_paths)
    from pr_triage import fallback, validate, select, render_preview, html_summary, markdown_summary
    reqs = stakeholder_requirements or {}
    initial = json.loads(Path(triage).read_text()) if triage else fallback(files)
    assessment = validate(initial, files, head_sha, reqs, explicit=bool(triage))
    if not 0 <= max_code_previews <= 10:
        raise ValueError('--max-code-previews must be between 0 and 10.')
    output = Path(output).resolve()
    # Never overwrite a previous capture or allow accidental writes over source files.
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    manifest = dict(version=1, kind='pr-evidence', repo=str(root), base_sha=base_sha,
                    merge_base_sha=merge_base, head_sha=head_sha,
                    captured_at=datetime.now(timezone.utc).isoformat(),
                    dirty_worktree=bool(git(root, 'status', '--porcelain')),
                    scope='Committed merge-base..head only; no tests or app actions executed.', files=files,
                    status='planning')
    # A text-only preliminary draft is available before any model call or screenshot work.
    preliminary = markdown_summary(assessment) + '\n## Changed-file inventory\n\n' + '\n'.join('- ' + f['path'] for f in files)
    (output / 'draft.md').write_text('# Local planning draft — not publishable yet\n\n' + preliminary)
    (output / 'index.html').write_text('<!doctype html><meta charset="utf-8"><h1>Local planning draft</h1><pre>' + html.escape(preliminary) + '</pre>')
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=True))
    if progress:
        progress(f'Found {len(files)} changed files. Identifying architectural outcomes before selecting evidence.')
        progress('Preliminary text-only review: ' + (output / 'index.html').as_uri())
    if assessor and not triage:
        try:
            assessment = validate(assessor(files, head_sha), files, head_sha, reqs)
        except (ValueError, OSError, subprocess.TimeoutExpired) as error:
            assessment['warning'] = 'Agent assessment rejected/unavailable; conservative source-signal fallback: ' + str(error)
            if progress:
                progress(assessment['warning'])
    selected = select(assessment, files, supplied, max_code_previews)
    assessment['full_code_evidence'] = full_code
    manifest['triage'] = assessment
    manifest['draft_author'] = assessment['author']
    (output / 'triage.json').write_text(json.dumps(assessment, indent=2, ensure_ascii=True))
    cards, inventory = [], []
    if progress:
        progress(f'ATAM-informed triage: {len(assessment["groups"])} groups; '
                 + ('exhaustive screenshots explicitly requested.' if full_code else f'{len(selected)} focused code previews (budget {max_code_previews}).'))
    for index, item in enumerate(files, 1):
        if progress:
            progress(f'[{index}/{len(files)}] Recording full diff: {item["path"]}')
        prefix = f'change-{index:03}'
        patch_path = output / (prefix + '.diff')
        patch_path.write_text(item['patch'], encoding='utf-8')
        item['patch_file'] = patch_path.name
        item['code_images'] = []
        item['authored_note'] = notes.get(item['path']) or selected.get(item['path'], {}).get('note')
        item['code_cache_hit'] = False
        if full_code:
            item['code_images'] = code_images(item['patch'], output, prefix, path=item['path'],
                changed_paths=[entry['path'] for entry in files], summary=item['authored_note'])
            item['code_evidence_status'] = 'exhaustive-opt-in'
        elif item['path'] in selected:
            choice = selected[item['path']]
            item['code_images'], item['code_cache_hit'] = render_preview(item, output, prefix,
                [entry['path'] for entry in files], choice['quote'], item['authored_note'], refresh=refresh)
            item['code_evidence_status'] = 'focused-excerpt'
            if progress:
                progress(('Reused cached' if item['code_cache_hit'] else 'Rendered') + ' focused preview: ' + item['path'])
        else:
            item['code_evidence_status'] = 'text-diff-only; no screenshot selected'
        doc = make_document(str(patch_path), title=f"PR change: {item['path']}")
        doc['annotations'] = [dict(start_line=1, end_line=len(doc['lines']), kind='evidence',
                                   label=f"{item['status']} {item['path']}",
                                   note=f'Committed diff {merge_base[:12]}..{head_sha[:12]}; not proof of runtime behavior.')]
        item['code_citations'] = save_snapshot(doc)
        item['screenshot_citations'] = []
        for page, image in enumerate(item['code_images'], 1):
            if progress:
                progress(f'[{index}/{len(files)}] Saving code page {page}/{len(item["code_images"])}: {item["path"]}')
            item['screenshot_citations'].append(save_snapshot(doc, screenshot=str(output / image))[0])
        item['behavior_status'] = 'not-tested'
        item['attachments'] = []
        for number, attached in enumerate(supplied):
            if attached['path'] != item['path']:
                continue
            if progress:
                progress(f'[{index}/{len(files)}] Capturing supplied {attached["kind"]} evidence')
            name = f'{prefix}-visual-{number}'
            if attached['kind'] == 'diagram':
                from pr_visuals import diagram_image
                visual = diagram_image(attached, root, head_sha, output, name, base=merge_base)
            elif attached['kind'] == 'pdf-page':
                from pr_visuals import pdf_image
                visual = pdf_image(attached, root, merge_base, head_sha, item, output, name)
            else:
                visual = app_image(attached, output, name)
            visual.update(kind=attached['kind'], note=attached['note'])
            visual.setdefault('provenance', 'User-supplied; commit binding asserted by caller, not independently verified.')
            app_doc = dict(doc, annotations=[dict(doc['annotations'][0],
                           label=attached['kind'] + ': ' + item['path'], note=attached['note'])])
            visual['citations'] = save_snapshot(app_doc, screenshot=str(output / visual['image']),
                original_screenshot=str(output / visual['original']) if visual.get('original') else None)
            item['attachments'].append(visual)
            if attached['kind'] in ('app-screenshot', 'real-overlay'):
                item['behavior_status'] = 'supplied-capture-not-verified'
        before = [a for a in item['attachments'] if a['kind'] == 'pdf-page' and a['version'] == 'base']
        after = [a for a in item['attachments'] if a['kind'] == 'pdf-page' and a['version'] == 'head']
        if len(before) == len(after) == 1:
            from pr_callout import pdf_comparison
            comparison = pdf_comparison(before[0], after[0], output, prefix + '-pdf-comparison')
            comparison_doc = dict(doc, annotations=[dict(doc['annotations'][0],
                label='PDF before/after: ' + item['path'],
                note='Explicitly selected, quote-checked passages: ' + comparison['status'] + '. Not a semantic PDF diff.')])
            comparison['citations'] = save_snapshot(comparison_doc, screenshot=str(output / comparison['image']))
            item['pdf_comparison'] = comparison
        from pr_compare import diagram_comparison, ui_comparison
        for kind, key, renderer in (('diagram', 'diagram_comparison', diagram_comparison),
                                    ('app-screenshot', 'ui_comparison', ui_comparison)):
            old = [a for a in item['attachments'] if a['kind'] == kind and a.get('version') == 'base']
            new = [a for a in item['attachments'] if a['kind'] == kind and a.get('version') == 'head']
            if len(old) == len(new) == 1:
                comparison = renderer(old[0], new[0], output, prefix + '-' + key)
                comparison_doc = dict(doc, annotations=[dict(doc['annotations'][0], label=key + ': ' + item['path'],
                    note='Explicit before/after evidence: ' + comparison['status'] + '. Not independent runtime verification.')])
                comparison['citations'] = save_snapshot(comparison_doc, screenshot=str(output / comparison['image']))
                item[key] = comparison
        pages = [f'<a href="{image}"><img loading="lazy" src="{image}" alt="Code workspace page"></a>'
                 for image in item['code_images']]
        images = pages[0] if pages else ''
        if len(pages) > 1:
            images += f'<details><summary>All {len(pages)} code pages</summary>' + ''.join(pages[1:]) + '</details>'
        for key in ('pdf_comparison', 'diagram_comparison', 'ui_comparison'):
            if item.get(key):
                comparison = item[key]
                images += (f'<h3>{key}: {comparison["status"]}</h3>'
                           f'<img src="{comparison["image"]}" alt="Explicit before/after comparison">')
        for attached in item['attachments']:
            images += (f'<h3>{html.escape(attached["kind"] + " " + attached.get("version", ""))}</h3>'
                       f'<p>{html.escape(attached["note"])}</p>'
                       f'<p>{html.escape(attached["provenance"])}</p>'
                       f'<img loading="lazy" src="{attached["image"]}" alt="Related visual evidence">')
        inventory.append(f'<tr><td>{html.escape(item["status"] + " " + item["path"])}</td>'
                         f'<td>{item["code_evidence_status"]}</td><td>{item["behavior_status"]}</td>'
                         f'<td><a href="{patch_path.name}">Full diff</a></td></tr>')
        if images:
            cards.append((item['path'], f'<section><h2>{html.escape(item["path"])}</h2>'
                         f'<p>{html.escape(item["authored_note"] or "Selected source/visual evidence")}</p>'
                         f'<a href="{patch_path.name}">Full source diff</a> · '
                         f'<a href="{item["code_citations"][0]["url"]}">PageGuide citation</a>{images}</section>'))
    # Reuse the existing evidence-collection viewer rather than inventing a PR viewer.
    from collection_model import build_collection
    entries = []
    for item in files:
        sources = [(citation, f'code page {page}',
                    f'{item["status"]} {item["path"]}: code diff captured; behavior {item["behavior_status"]}.')
                   for page, citation in enumerate(item['screenshot_citations'], 1)]
        for attached in item['attachments']:
            label = attached['kind'] + ' ' + attached.get('version', '')
            sources.extend((citation, label, attached['note'] + ' ' + attached['provenance'])
                           for citation in attached['citations'])
        for key in ('pdf_comparison', 'diagram_comparison', 'ui_comparison'):
            if item.get(key):
                comparison = item[key]
                sources.extend((citation, key, comparison['status'] + '; explicit captures or authored graph, not runtime proof.')
                               for citation in comparison['citations'])
        if not sources:
            sources = [(item['code_citations'][0], 'text diff / inventory',
                        item['path'] + ': full source diff retained; no screenshot selected. Runtime behavior not established.')]
        for citation, label, claim in sources:
            entries.append(dict(id=f'evidence-{len(entries) + 1}', citation=citation['url'],
                                label=f'{item["path"]} / {label}', claim=claim))
    def group_rank(path):
        return next((i for i, group in enumerate(assessment['groups']) if path in group['files']), len(assessment['groups']))
    entries.sort(key=lambda entry: (entry['label'].endswith('text diff / inventory'),
                 group_rank(entry['label'].rsplit(' / ', 1)[0]), 'comparison' not in entry['label']))
    cards.sort(key=lambda card: group_rank(card[0]))
    manifest['walkthrough_citations'] = []
    for start in range(0, len(entries), 32):
        if progress:
            progress(f'Building terminal collection {start // 32 + 1}/{(len(entries) + 31) // 32} ({len(entries)} captures total)')
        batch = entries[start:start + 32]
        plan = dict(version=1, title=f'PR evidence {head_sha[:12]} / part {start // 32 + 1}',
                    items=[{k: v for k, v in entry.items() if k != 'claim'} for entry in batch],
                    answer=[dict(text=entry['claim'], evidence=[entry['id']]) for entry in batch])
        plan_path = output / f'collection-{start // 32 + 1}.json'
        plan_path.write_text(json.dumps(plan, ensure_ascii=True))
        manifest['walkthrough_citations'].append(save_snapshot(build_collection(plan_path))[0])
    by_path = {item['path']: item for item in files}
    for group in assessment['groups']:
        group['source_links'] = [dict(reference, diff=by_path[reference['path']]['patch_file'])
                                 for reference in group['evidence']]
    (output / 'triage.json').write_text(json.dumps(assessment, indent=2, ensure_ascii=True))
    manifest['status'] = 'ready'
    manifest['selection_metrics'] = dict(code_previews=sum(len(f['code_images']) for f in files),
        cache_hits=sum(f['code_cache_hit'] for f in files), text_only_files=sum(not f['code_images'] for f in files))
    (output / 'index.html').write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>PageGuide PR evidence</title>'
        '<style>body{background:#020617;color:#e2e8f0;font:16px system-ui;max-width:1160px;margin:40px auto;padding:16px}'
        'a{color:#fbbf24}section{background:#0f172a;padding:20px;margin:24px 0;border-radius:12px}'
        'img{display:block;max-width:100%;margin:16px 0}h2{overflow-wrap:anywhere}</style>'
        f'<h1>PageGuide · PR change evidence</h1><p>{len(files)} changed files · '
        f'{merge_base[:12]} → {head_sha[:12]}</p><p>{html.escape(manifest["scope"])}</p>'
        '<p>Code panels are static workspace-style exports with source line numbers and annotation arrows, not live desktop overlays. '
        'App captures are labelled separately. Uncommitted changes are excluded.</p>'
        + html_summary(assessment) + ''.join(card[1] for card in cards)
        + '<section><h2>All changed files — complete textual diffs</h2><table><tr><th>File</th><th>Code evidence</th><th>Runtime</th><th>Source</th></tr>'
        + ''.join(inventory) + '</table></section></html>')
    from pr_publish import body
    (output / 'draft.md').write_text(body(manifest, description=assessment['overview']))
    (output / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=True) + '\n')
    return manifest


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == 'publish':
        from pr_publish import main as publish_main
        return publish_main(argv[1:])
    parser = argparse.ArgumentParser(description='Prepare a local PR draft and evidence. Never publishes without a separate publish --approve command.')
    parser.add_argument('--repo', default='.')
    parser.add_argument('--base', default='origin/main')
    parser.add_argument('--head', default='HEAD')
    parser.add_argument('--output', help='New report directory; defaults to a unique pageguide-output/pr-* directory')
    parser.add_argument('--description', help='Agent/user-authored Markdown introduction with purpose and setup')
    parser.add_argument('--triage', help='Authored ATAM-informed groups JSON, pinned with head_sha')
    parser.add_argument('--requirements', help='Explicit stakeholder requirements and importance ratings JSON')
    parser.add_argument('--max-code-previews', type=int, default=3, help='Total focused code image budget, 0-10; default 3')
    parser.add_argument('--full-code-evidence', action='store_true', help='Explicit opt-in to the old exhaustive screenshot export')
    parser.add_argument('--refresh', action='store_true', help='Reassess and regenerate code previews instead of reusing caches')
    parser.add_argument('--agent', choices=('auto', 'pi', 'opencode', 'codex', 'claude', 'none'), default='auto',
                        help='Installed agent used only for draft text; its configured model provider may receive the diff')
    parser.add_argument('--agent-timeout', type=float, default=90, help='Maximum seconds for draft text generation; default 90')
    parser.add_argument('--no-agent', action='store_true', help='Do not send diffs to a model; render deterministic local evidence only')
    parser.add_argument('--open', action='store_true', help='Open the local HTML report after generation')
    parser.add_argument('--attachments', help='Explicit local capture manifest JSON')
    args = parser.parse_args(argv)
    if not args.output:
        args.output = str(Path(args.repo) / 'pageguide-output' / ('pr-' + datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6]))
    started = time.monotonic()
    result = None
    def progress(message):
        print(f'pg pr [{time.monotonic() - started:5.1f}s] {message}', file=sys.stderr, flush=True)
    progress('Preparing a local PR draft. Ctrl+C cancels without publishing.')
    progress('Output: ' + str(Path(args.output).resolve()))
    try:
        if args.agent_timeout <= 0:
            raise ValueError('--agent-timeout must be positive.')
        import importlib.util
        input_plan = json.loads(Path(args.attachments).read_text()) if args.attachments else {}
        needs_pdf = (isinstance(input_plan, dict) and isinstance(input_plan.get('items', []), list)
                     and any(item.get('kind') == 'pdf-page' for item in input_plan.get('items', [])
                             if isinstance(item, dict)))
        missing_pdf = needs_pdf and importlib.util.find_spec('pymupdf') is None
        if importlib.util.find_spec('PIL') is None or missing_pdf:
            from setup_env import main as setup_main, reexec_in_venv
            print('Installing PR rendering dependencies in the isolated PageGuide environment.', file=sys.stderr)
            if setup_main(['--pr']) != 0:
                return 1
            reexec_in_venv('pdf' if missing_pdf else 'pr')
        from pr_triage import requirements, prompt, cached_assessment
        reqs = requirements(args.requirements)
        assessor = None
        if not args.description and not args.triage and not args.no_agent and args.agent != 'none':
            def assessor(files, head):
                from git_diff import explain
                patch_text = '\n'.join(item['patch'] for item in files)
                progress('Assessing logical changes BEFORE screenshots; checking for an unchanged validated assessment.')
                if len(patch_text.encode()) > MAX_PATCH:
                    raise ValueError('Combined diff exceeds agent context limit; supply --triage or use conservative fallback.')
                def assess_model():
                    progress(f'Calling installed agent (limit {args.agent_timeout:g}s); its model provider may receive the diff.')
                    raw = explain(Path(args.repo), patch_text, agent=args.agent, timeout=args.agent_timeout, system_prompt=prompt(reqs))
                    raw = re.sub(r'^```(?:json)?\s*|\s*```$', '', raw.strip())
                    data = json.loads(raw)
                    if not isinstance(data, dict):
                        raise ValueError('Agent must return a structured triage JSON object.')
                    data['author'] = 'installed-agent assessment; source anchors checked, risk judgments require review'
                    return data
                data, hit = cached_assessment(files, head, reqs, args.agent, assess_model, refresh=args.refresh)
                data['assessment_cache_hit'] = hit
                if hit:
                    progress('Reused validated assessment for unchanged commit, requirements and prompt (no model call).')
                return data
        result = build(args.repo, args.base, args.head, args.output, args.attachments, progress=progress,
                       triage=args.triage, stakeholder_requirements=reqs, assessor=assessor,
                       max_code_previews=args.max_code_previews, full_code=args.full_code_evidence, refresh=args.refresh)
        description = Path(args.description).read_text() if args.description else result['triage']['overview']
        from pr_publish import body
        report = Path(args.output).resolve()
        progress('Curated local evidence and draft are ready.')
        progress('Preview ready: ' + (report / 'index.html').as_uri())
        (report / 'description.md').write_text(description)
        (report / 'draft.md').write_text(body(result, description=description))
        (report / 'manifest.json').write_text(json.dumps(result, indent=2, ensure_ascii=True) + '\n')
        preview = report / 'index.html'
        page = preview.read_text()
        page = page.replace('<h1>PageGuide', '<section><h2>Local PR draft / not published</h2>'
            '<a href="draft.md">Review draft.md</a><pre style="white-space:pre-wrap">' + html.escape(description or 'Review the source evidence below.')
            + '</pre><p>After approval: pg pr publish THIS_REPORT --approve</p></section><h1>PageGuide', 1)
        preview.write_text(page)
        if args.open:
            import webbrowser
            webbrowser.open(preview.as_uri())
    except KeyboardInterrupt:
        print('\npg pr: Cancelled. Nothing was pushed or uploaded.', file=sys.stderr)
        report = Path(args.output).resolve()
        if (report / 'draft.md').is_file():
            try:
                state = json.loads((report / 'manifest.json').read_text()).get('status', 'planning')
            except (OSError, ValueError):
                state = 'planning'
            label = 'Completed local draft retained' if state == 'ready' else 'Preliminary planning draft retained (not publishable yet)'
            print(f'{label}: {report / "draft.md"}', file=sys.stderr)
            print(f'Preview: {(report / "index.html").as_uri()}', file=sys.stderr)
        elif report.exists():
            print(f'Partial artifacts retained in {report}. Rerun pg pr to create a fresh report.', file=sys.stderr)
        return 130
    except (ValueError, OSError, KeyError, ImportError) as error:
        print(f'pageguide pr: {error}', file=sys.stderr)
        print('Code image rendering requires Pillow: python3 -m pip install Pillow', file=sys.stderr)
        return 1
    print(f'PR evidence: {len(result["files"])} changed files, head {result["head_sha"][:12]}')
    print(f'ATAM-informed review: {len(result["triage"]["groups"])} logical groups; '
          f'{result["selection_metrics"]["code_previews"]} code previews, {result["selection_metrics"]["cache_hits"]} cached. Full textual diffs retained.')
    print(f'Preview: {(Path(args.output).resolve() / "index.html").as_uri()}')
    print(f'Draft: {Path(args.output).resolve() / "draft.md"}')
    print(f'Not published. After review: pg pr publish {str(Path(args.output).resolve())!r} --approve')
    for citation in result['walkthrough_citations']:
        print('Walkthrough:', citation['url'])
    for item in result['files']:
        print(f'  {item["status"]} {item["path"]} [behavior: {item["behavior_status"]}]')
        print('   ', item['code_citations'][0]['url'])
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

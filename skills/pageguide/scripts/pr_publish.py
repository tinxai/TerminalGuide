"""Approval-gated GitHub publication for a previously reviewed local PR draft."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote
import uuid

START = '<!-- pageguide-pr:start -->'
END = '<!-- pageguide-pr:end -->'


def run(command, cwd=None, payload=None):
    result = subprocess.run(command, cwd=cwd, input=json.dumps(payload) if payload is not None else None,
                            text=True, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.strip() or result.stdout.strip() or 'Command failed.')
    return result.stdout.strip()


def gh(endpoint, method='GET', payload=None):
    command = ['gh', 'api', '--method', method, endpoint]
    if payload is not None:
        command += ['--input', '-']
    return json.loads(run(command, payload=payload))


def artifacts(report, manifest):
    """Only generated top-level PNG/diff artifacts, never arbitrary local inputs."""
    names = set()
    for item in manifest['files']:
        names.update(item['code_images'])
        names.add(item['patch_file'])
        for visual in item['attachments']:
            names.update(visual[key] for key in ('image', 'original') if visual.get(key))
        for key in ('pdf_comparison', 'diagram_comparison', 'ui_comparison'):
            if item.get(key):
                names.add(item[key]['image'])
    for name in names:
        if (not re.fullmatch(r'change-[0-9]+[-_a-zA-Z0-9]*\.(png|diff)', name)
                or (report / name).is_symlink() or not (report / name).is_file()):
            raise ValueError('Unsafe or missing generated artifact: ' + str(name))
    return sorted(names)


def body(manifest, asset_url='', description=''):
    """A draft and its published version differ only in where image URLs point."""
    def url(name):
        return asset_url + quote(name) + ('?raw=true' if asset_url and name.endswith('.png') else '')
    lines = [description.strip() or '# Visual change review\n\nReview the committed changes and explicit evidence below.',
             '', f'**Source commit:** `{manifest["head_sha"]}` · **{len(manifest["files"])} changed files**',
             '']
    if manifest.get('triage'):
        from pr_triage import markdown_summary
        lines += [markdown_summary(manifest['triage']), '']
    lines += ['## Selected PageGuide evidence', '',
             'Code images are static source evidence. Diagrams are authored source-backed explanations. '
             'UI captures are caller-supplied, not independent test verification.', '']
    groups = manifest.get('triage', {}).get('groups', [])
    ranked_files = sorted(manifest['files'], key=lambda item: next(
        (i for i, group in enumerate(groups) if item['path'] in group['files']), len(groups)))
    for item in ranked_files:
        if not item['code_images'] and not item['attachments']:
            continue
        lines += ['### ' + item['path'], '', item.get('authored_note') or 'Selected visual evidence.', '',
                  f'Runtime coverage: **{item["behavior_status"]}** · [Full diff]({url(item["patch_file"])})', '']
        if item['code_images']:
            lines += [f'![Focused code evidence]({url(item["code_images"][0])})', '']
        if len(item['code_images']) > 1:
            lines += ['<details><summary>Remaining code pages</summary>', '']
            for image in item['code_images'][1:]:
                lines += [f'![Code page]({url(image)})', '']
            lines += ['</details>', '']
        for key in ('diagram_comparison', 'ui_comparison', 'pdf_comparison'):
            if item.get(key):
                visual = item[key]
                lines += ['#### ' + key.replace('_', ' '), '',
                          f'![Explicit before/after]({url(visual["image"])})', '',
                          'Status: `' + visual['status'] + '`.', '']
                if visual.get('delta'):
                    lines += ['Added components: ' + (', '.join(visual['delta']['added']) or 'none') + '.', '']
        if item['attachments']:
            lines += ['<details><summary>Individual visual captures and provenance</summary>', '']
            for visual in item['attachments']:
                lines += ['**' + visual['kind'] + ' ' + visual.get('version', '') + '** — ' + visual['note'], '',
                          visual['provenance'], '', f'![Visual evidence]({url(visual["image"])})', '']
            lines += ['</details>', '']
    lines += ['## Complete changed-file inventory', '',
              '| File | Code evidence | Full source |', '| --- | --- | --- |']
    for item in manifest['files']:
        lines += ['| ' + item['path'].replace('|', '/') + ' | '
                  + item.get('code_evidence_status', 'source diff') + ' | [Full diff]('
                  + url(item['patch_file']) + ') |']
    lines += ['', '## Scope', '', 'Only committed merge-base-to-head changes are included. '
              'No app actions or tests were run by report generation. Missing captures remain not tested. '
              'Publishing requires explicit approval. Regenerate after changing commits.', '']
    return '\n'.join(lines)


def merge_body(existing, generated, replace=False):
    managed = START + '\n' + generated + '\n' + END
    if replace:
        return managed
    if START in existing and END in existing:
        before, rest = existing.split(START, 1)
        _, after = rest.split(END, 1)
        return before + managed + after
    return (existing.rstrip() + '\n\n' if existing.strip() else '') + managed


def publish(report, title=None, remote='origin', base='main', approve=False, replace=False):
    if not approve:
        raise ValueError('Review the local draft first. Publication requires --approve; nothing was uploaded.')
    report = Path(report).resolve()
    manifest = json.loads((report / 'manifest.json').read_text())
    if manifest.get('status', 'ready') != 'ready':
        raise ValueError('This report is still planning/incomplete. Finish evidence generation and review it before publication.')
    root = Path(manifest['repo'])
    current = run(['git', 'rev-parse', 'HEAD'], cwd=root)
    if current != manifest['head_sha']:
        raise ValueError('Stale draft: HEAD changed. Regenerate before publishing.')
    if run(['git', 'diff', 'HEAD', '--name-only'], cwd=root):
        raise ValueError('Commit tracked working-tree changes and regenerate before publishing.')
    if not re.fullmatch(r'[A-Za-z0-9._-]+', remote) or base.startswith('-'):
        raise ValueError('Invalid remote or base branch.')
    branch = run(['git', 'symbolic-ref', '--short', 'HEAD'], cwd=root)
    if branch == base:
        raise ValueError('Create a feature branch before publishing a PR.')
    remote_url = run(['git', 'remote', 'get-url', remote], cwd=root)
    match = re.fullmatch(r'(?:git@github\.com:|https://github\.com/)([\w.-]+/[\w.-]+?)(?:\.git)?', remote_url)
    if not match:
        raise ValueError('Publishing supports explicit GitHub SSH/HTTPS remotes only.')
    repository = match.group(1)
    names = artifacts(report, manifest)
    description = (report / 'description.md').read_text() if (report / 'description.md').exists() else ''
    # draft.md is the actual reviewed body, not an unreviewed regeneration at publish time.
    reviewed = (report / 'draft.md').read_text()
    run(['gh', 'auth', 'status'])
    existing = gh(f'repos/{repository}/pulls?state=open&base={quote(base, safe="")}'
                  f'&head={quote(repository.split("/")[0] + ":" + branch, safe="")}')
    if len(existing) > 1:
        raise ValueError('Multiple matching PRs; select one manually.')
    # Do not force push or switch the user's checkout.
    run(['git', 'push', remote, f'HEAD:refs/heads/{branch}'], cwd=root)
    fingerprint = hashlib.sha256(reviewed.encode() + b''.join(
        name.encode() + hashlib.sha256((report / name).read_bytes()).digest() for name in names)).hexdigest()
    publication_file = report / 'publication.json'
    previous = json.loads(publication_file.read_text()) if publication_file.exists() else {}
    if (previous.get('fingerprint') == fingerprint and previous.get('repository') == repository
            and re.fullmatch(r'[0-9a-f]{40}', previous.get('evidence_commit', ''))):
        evidence_commit = previous['evidence_commit']
        evidence_branch = previous['evidence_branch']
    else:
        evidence_branch = f'pageguide/evidence/{current[:12]}-{uuid.uuid4().hex[:8]}'
        with tempfile.TemporaryDirectory(prefix='pageguide-publish-') as directory:
            stage = Path(directory)
            run(['git', 'init', '-q'], cwd=stage)
            identity = run(['git', 'var', 'GIT_AUTHOR_IDENT'], cwd=root)
            run(['git', 'config', 'user.name', identity.split(' <')[0]], cwd=stage)
            run(['git', 'config', 'user.email', identity.split('<', 1)[1].split('>', 1)[0]], cwd=stage)
            for name in names:
                shutil.copyfile(report / name, stage / name)
            (stage / 'README.md').write_text(reviewed)
            run(['git', 'add', '--', *names, 'README.md'], cwd=stage)
            run(['git', '-c', 'commit.gpgSign=false', 'commit', '-qm', f'PageGuide evidence for {current}'], cwd=stage)
            evidence_commit = run(['git', 'rev-parse', 'HEAD'], cwd=stage)
            run(['git', 'push', remote_url, f'HEAD:refs/heads/{evidence_branch}'], cwd=stage)
        previous = dict(repository=repository, source_commit=current, evidence_commit=evidence_commit,
                        evidence_branch=evidence_branch, fingerprint=fingerprint)
        # Persist upload recovery information even if the later PR request fails.
        publication_file.write_text(json.dumps(previous, indent=2))
    prefix = f'https://github.com/{repository}/blob/{evidence_commit}/'
    generated = reviewed
    # Rewrite only the explicit generated asset URLs; preserve reviewed prose.
    for name in names:
        generated = generated.replace('](' + name + ')', '](' + prefix + quote(name) +
                                      ('?raw=true' if name.endswith('.png') else '') + ')')
    if existing:
        number = existing[0]['number']
        pr = gh(f'repos/{repository}/pulls/{number}')
        payload = {'body': merge_body(pr.get('body') or '', generated, replace=replace)}
        if title:
            payload['title'] = title
        result = gh(f'repos/{repository}/pulls/{number}', 'PATCH', payload)
    else:
        result = gh(f'repos/{repository}/pulls', 'POST', dict(
            title=title or ('Review ' + branch), base=base, head=branch,
            body=merge_body('', generated)))
    previous['pr_url'] = result['html_url']
    publication_file.write_text(json.dumps(previous, indent=2))
    return previous


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', help='Previously generated local report directory')
    parser.add_argument('--approve', action='store_true', help='Explicitly authorize source/image uploads and PR creation/update')
    parser.add_argument('--title')
    parser.add_argument('--base', default='main')
    parser.add_argument('--remote', default='origin')
    parser.add_argument('--replace-body', action='store_true', help='Replace the entire existing PR description, not just the managed section')
    args = parser.parse_args(argv)
    try:
        result = publish(args.report, args.title, args.remote, args.base, args.approve, args.replace_body)
    except KeyboardInterrupt:
        print('\npageguide pr publish: Interrupted. Some uploads may have completed; check publication.json and the repository before retrying.', file=sys.stderr)
        return 130
    except (ValueError, OSError, KeyError) as error:
        print('pageguide pr publish: ' + str(error), file=sys.stderr)
        return 1
    print('PR:', result['pr_url'])
    return 0

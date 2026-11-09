"""Optional source-backed diagram and quote-checked PDF exports for PR evidence."""
import hashlib
from pathlib import Path
import json
import tempfile


def diagram_image(item, root, head, output, name, base=None):
    from code_diagram_v2 import render, html_page
    from herdr_integration import save_snapshot
    from pr_evidence import git
    from pr_render import ansi_image
    from workspace_model import build_workspace, relative_path
    from workspace_verify import verify_workspace

    version = item.get('version', 'head')
    sha = base if version == 'base' else head
    if not sha:
        raise ValueError('Base diagram needs the reviewed merge-base commit.')
    source = Path(item['workspace'])
    plan = json.loads(source.read_text())
    if (source.parent / plan.get('root', '.')).resolve() != root.resolve():
        raise ValueError('Diagram workspace root must match the reviewed repository.')
    if not isinstance(plan.get('files'), list) or not 1 <= len(plan['files']) <= 64:
        raise ValueError('Diagram requires 1-64 explicit source files.')
    # Materialize only selected committed blobs, never change the user's checkout.
    with tempfile.TemporaryDirectory(prefix='pageguide-diagram-') as directory:
        stage = Path(directory)
        for file in plan['files']:
            path = relative_path(file['path'])
            blob = git(root, 'show', f'{sha}:{path}')
            if len(blob) > 10 * 1024 * 1024:
                raise ValueError('Diagram source exceeds 10 MiB.')
            target = stage / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(blob)
        staged_plan = dict(plan, root=str(stage))
        staged = stage / '.workspace.json'
        staged.write_text(json.dumps(staged_plan))
        doc = build_workspace(staged)
    doc.update(root=str(root), path=str(root))
    if not doc['flow']:
        raise ValueError('Diagram requires an authored source-linked flow.')
    # Quotes/anchors are checked by the workspace model. Structural edge findings
    # remain explicit; an authored architecture is not a captured runtime trace.
    findings, summary = verify_workspace(doc)
    citations = save_snapshot(doc)
    unsupported = {(entry['from'], entry['to']) for entry in findings
                   if entry.get('code') == 'edge-unsupported'}
    suspects = {index for index, edge in enumerate(doc['edges'])
                if (edge['from'], edge['to']) in unsupported}
    ansi, metadata = render(doc, width=151, root_dir=str(root), suspect=suspects)
    target = output / (name + '.png')
    ansi_image(ansi, target)
    (output / (name + '.html')).write_text(html_page(doc, root_dir=str(root), suspect=suspects))
    anchors = {(file['path'], note['id']): '\n'.join(file['lines'][note['start_line'] - 1:note['end_line']])
               for file in doc['files'] for note in file['annotations']}
    nodes = {node['id']: dict(label=node['label'], kind=node['kind'], file=node['file'],
                source_sha256=hashlib.sha256(anchors[(node['file'], node['annotation'])].encode()).hexdigest())
             for node in doc['flow']}
    regions = {node['id']: [16 + node['x'] * 10, 24 + node['y'] * 22,
                           node['width'] * 10, node['height'] * 22] for node in metadata['node_hits']}
    return dict(image=target.name, sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                version=version, source_commit=sha, nodes=nodes, node_regions=regions,
                edges=[dict(edge) for edge in doc['edges']],
                workspace_citations=citations, structural_summary=summary, findings=findings,
                provenance=f'Authored architecture; quoted sources read from reviewed {version} commit {sha}. Not a runtime trace.')


def pdf_image(item, root, base, head, change, output, name):
    from pdf_evidence import cite_pdf
    from pr_evidence import git
    from pr_callout import pdf_panel
    try:
        import pymupdf as fitz
    except ImportError:
        raise ValueError('PDF page evidence requires optional PyMuPDF>=1.24.') from None
    version = item.get('version', 'head')
    if 'pdf' in item:
        source = Path(item['pdf'])
        if not source.is_file() or source.stat().st_size > 64 * 1024 * 1024:
            raise ValueError('Related PDF must exist and be at most 64 MiB.')
        provenance = 'Caller-supplied related PDF; correspondence to this build is not independently verified.'
    else:
        sha = head if version == 'head' else base
        path = change['path'] if version == 'head' else change['old_path']
        if not path.lower().endswith('.pdf'):
            raise ValueError('For a related code change, explicitly supply a local pdf file.')
        data = git(root, 'show', f'{sha}:{path}')
        if len(data) > 64 * 1024 * 1024:
            raise ValueError('Committed PDF exceeds 64 MiB.')
        source = output / (name + '-source.pdf')
        source.write_bytes(data)
        provenance = f'PDF bytes from reviewed {version} commit {sha}; quote location checked, not a semantic diff.'
    directory = output / (name + '-pdf')
    page = item['page']
    result = cite_pdf(str(source), page, item['quote'], item['note'], str(directory),
                      label=f'{version.upper()} / PDF change evidence', occurrence=item.get('occurrence'),
                      color='orange', dpi=120)
    with fitz.open(source) as document:
        target = document[page - 1]
        rect = fitz.Rect(result['rectangles'][0])
        for coordinates in result['rectangles'][1:]:
            rect |= fitz.Rect(coordinates)
        rect = rect * target.rotation_matrix
        scale = result['dpi'] / 72
        from PIL import Image
        with Image.open(directory / 'highlighted.png') as screenshot:
            width, height = screenshot.size
        x, y = max(0, int(rect.x0 * scale)), max(0, int(rect.y0 * scale))
        right, bottom = min(width, int(rect.x1 * scale) + 2), min(height, int(rect.y1 * scale) + 2)
    visual = pdf_panel(directory / 'highlighted.png', directory / 'original.png',
                       [x, y, right - x, bottom - y], version, result['matched_quote'],
                       output, name, label=item.get('callout_label'))
    visual.update(pdf_citations=result['citations'], pdf_sha256=result['sha256'],
                  page=page, version=version, quote=result['matched_quote'],
                  provenance=provenance)
    return visual

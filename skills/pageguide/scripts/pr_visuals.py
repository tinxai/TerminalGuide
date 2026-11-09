"""Optional source-backed diagram and quote-checked PDF exports for PR evidence."""
import hashlib
from pathlib import Path
import shutil


def diagram_image(item, root, head, output, name):
    from code_diagram_v2 import render, html_page
    from herdr_integration import save_snapshot
    from pageguide import clean
    from pr_evidence import git
    from pr_render import ansi_image
    from workspace_model import build_workspace
    from workspace_verify import verify_workspace

    doc = build_workspace(item['workspace'])
    if Path(doc['root']).resolve() != root.resolve():
        raise ValueError('Diagram workspace root must match the reviewed repository.')
    if not doc['flow']:
        raise ValueError('Diagram requires an authored source-linked flow.')
    for file in doc['files']:
        committed = git(root, 'show', f'{head}:{file["path"]}').decode('utf-8', errors='replace')
        if clean(committed) != file['source']:
            raise ValueError('Diagram source differs from reviewed head: ' + file['path'])
    # Quotes/anchors are checked by the workspace model. Structural edge findings
    # remain explicit; an authored architecture is not a captured runtime trace.
    findings, summary = verify_workspace(doc)
    citations = save_snapshot(doc)
    unsupported = {(entry['from'], entry['to']) for entry in findings
                   if entry.get('code') == 'edge-unsupported'}
    suspects = {index for index, edge in enumerate(doc['edges'])
                if (edge['from'], edge['to']) in unsupported}
    ansi, _ = render(doc, width=151, root_dir=str(root), suspect=suspects)
    target = output / (name + '.png')
    ansi_image(ansi, target)
    (output / (name + '.html')).write_text(html_page(doc, root_dir=str(root), suspect=suspects))
    return dict(image=target.name, sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                workspace_citations=citations, structural_summary=summary, findings=findings,
                provenance='Authored architecture; quoted sources match reviewed head. Not a runtime trace.')


def pdf_image(item, root, base, head, change, output, name):
    from pdf_evidence import cite_pdf
    from pr_evidence import app_image, git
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
    visual = app_image(dict(kind='pdf-page', image=str(directory / 'highlighted.png'),
                           region=[x, y, right - x, bottom - y]), output, name)
    # Original toggles to the real unmarked page, not the already-highlighted one.
    shutil.copyfile(directory / 'original.png', output / visual['original'])
    visual.update(pdf_citations=result['citations'], pdf_sha256=result['sha256'],
                  page=page, version=version, quote=result['matched_quote'],
                  provenance=provenance)
    return visual

"""Highlight verified PDF text with native annotations, then save image evidence.

PyMuPDF is optional and imported only for this command. No OCR, image generation,
browser, or language model is used to locate the requested text.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import unicodedata
from urllib.parse import urldefrag

import pageguide as pg
from evidence_image import MAX_IMAGE_PIXELS, read_screenshot
from herdr_integration import save_snapshot
from png_viewport import PNGViewport
from visual_retrieval import fetch, http_url

MAX_PDF_BYTES = 64*1024*1024
COLORS = {'yellow': (1,.85,0), 'blue': (.3,.7,1), 'green': (.3,.9,.4),
          'orange': (1,.6,.2), 'pink': (1,.45,.7), 'purple': (.75,.5,1)}


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).split())


def text_blocks(words):
    """Retain a word-coordinate map while folding line wraps and ligatures.

    A line-ending hyphen is joined only within the same block. Each half keeps
    its own original rectangle, so joining never paints across a column.
    """
    blocks = []
    previous = None
    for word in words:
        token = normalized(word[4])
        if not token: continue
        if previous is None or word[5]!=previous[5]:
            blocks.append(dict(text='', words=[], offsets=[]))
            previous = None
        block = blocks[-1]
        if previous is not None:
            joined = (previous[6]!=word[6] and block['text'].endswith('-')
                      and len(block['text'])>1 and block['text'][-2].isalpha()
                      and token[0].isalpha())
            if joined:
                block['text'] = block['text'][:-1]
                block['offsets'].pop()
            else:
                block['text'] += ' '
                block['offsets'].append(None)
        index = len(block['words'])
        block['words'].append(word)
        block['text'] += token
        block['offsets'].extend([index]*len(token))
        previous = word
    return blocks


def locate(blocks, quote, occurrence=None):
    needle = normalized(quote)
    if not needle or len(needle)>10000 or pg.clean(quote)!=quote:
        raise ValueError('Supply a nonempty PDF quote of at most 10,000 characters without controls.')
    pattern = re.compile(r'(?<!\w)'+re.escape(needle)+r'(?!\w)')
    matches = []
    for line,block in enumerate(blocks,1):
        for match in pattern.finditer(block['text']):
            indices = sorted({i for i in block['offsets'][match.start():match.end()] if i is not None})
            matches.append(dict(line=line,quote=match.group(),words=[block['words'][i] for i in indices]))
    if not matches:
        raise ValueError('Quote not found on this PDF page. Check the extracted wording; scanned pages need OCR, which this helper does not perform.')
    if occurrence is None and len(matches)>1:
        raise ValueError(f'Quote occurs {len(matches)} times on this page; choose --occurrence 1–{len(matches)} or a more specific quote.')
    selected = 1 if occurrence is None else occurrence
    if type(selected) is not int or not 1<=selected<=len(matches):
        raise ValueError('PDF quote occurrence is outside the matching range.')
    return dict(matches[selected-1],occurrence=selected,match_count=len(matches))


def cite_pdf(source, page_number, quote, note, output, label='Supporting passage',
             source_url=None, occurrence=None, color='yellow', dpi=120, slides=False, pptx=None):
    try:
        import pymupdf as fitz
    except ImportError:
        raise ValueError('PDF highlighting needs optional PyMuPDF. Install it in an isolated environment: python3 -m venv ~/.local/share/pageguide-pdf-venv; ~/.local/share/pageguide-pdf-venv/bin/pip install "PyMuPDF>=1.24"') from None
    if type(page_number) is not int or page_number<1:
        raise ValueError('PDF page must be a positive one-based integer.')
    if type(dpi) is not int or not 72<=dpi<=180 or color not in COLORS:
        raise ValueError('PDF resolution must be 72–180 DPI and color must be a supported highlight color.')
    if type(slides) is not bool:
        raise ValueError('Slides mode must be a boolean.')
    if pptx:
        pptx = Path(pptx).expanduser().absolute()
        if not slides or pptx.suffix.lower() != '.pptx' or not pptx.is_file():
            raise ValueError('--pptx needs an existing .pptx deck and --slides.')
    if any(not isinstance(v,str) or not v.strip() or pg.clean(v)!=v for v in (quote,note,label)):
        raise ValueError('PDF quote, note and label must be nonempty clean text.')
    output = Path(output).expanduser().absolute()
    if output.exists(): raise FileExistsError('Use a new PDF evidence output directory.')
    remote = source.startswith(('http://','https://'))
    if source_url: source_url = http_url(source_url)
    if remote:
        source = http_url(source)
        data = fetch(source,limit=MAX_PDF_BYTES)
        source_url = source_url or source
    else:
        with Path(source).expanduser().open('rb') as stream: data = stream.read(MAX_PDF_BYTES+1)
    if len(data)>MAX_PDF_BYTES or not data.startswith(b'%PDF'):
        raise ValueError('Source must be a PDF no larger than 64 MiB.')
    with fitz.open(stream=data,filetype='pdf') as pdf:
        if pdf.needs_pass: raise ValueError('Password-protected PDFs are not supported.')
        if not page_number<=len(pdf): raise ValueError('PDF page is outside the document.')
        page = pdf[page_number-1]
        if math.ceil(page.rect.width*dpi/72)*math.ceil(page.rect.height*dpi/72)>MAX_IMAGE_PIXELS:
            raise ValueError('Rendered PDF page exceeds 32 megapixels; use a lower DPI.')
        blocks = text_blocks(page.get_text('words',flags=fitz.TEXTFLAGS_WORDS & ~fitz.TEXT_DEHYPHENATE))
        match = locate(blocks,quote,occurrence)
        # Group only the selected words within each original line. Disjoint
        # lines/columns never become a single giant highlight rectangle.
        boxes = {}
        for word in match['words']:
            key = (word[5],word[6])
            rect = fitz.Rect(word[:4])
            boxes[key] = boxes[key] | rect if key in boxes else rect
        rects = list(boxes.values())
        if any(not page.rect.contains(rect*page.rotation_matrix) for rect in rects):
            raise ValueError('Matched PDF text lies outside the visible page.')
        with fitz.open() as marked:
            marked.insert_pdf(pdf,from_page=page_number-1,to_page=page_number-1)
            target = marked[0]
            original = target.get_pixmap(dpi=dpi,colorspace=fitz.csRGB,alpha=False).tobytes('png')
            annotation = target.add_highlight_annot([rect.quad for rect in rects])
            annotation.set_colors(stroke=COLORS[color]);annotation.set_opacity(.45)
            annotation.set_info(title='PageGuide',subject=label,content=note)
            annotation.update()
            target = marked.reload_page(target)
            pixmap = target.get_pixmap(dpi=dpi,colorspace=fitz.csRGB,alpha=False)
            annotated = pixmap.tobytes('png')
            bounds = fitz.Rect(rects[0])
            for rect in rects[1:]: bounds |= rect
            bounds = (bounds*target.rotation_matrix + (-18,-18,18,18)) & target.rect
            x = max(0,math.floor(bounds.x0*dpi/72))
            y = max(0,math.floor(bounds.y0*dpi/72))
            # PNG bounds use the actual rounded pixmap dimensions.
            pixwidth,pixheight = pixmap.width,pixmap.height
            right = min(pixwidth,math.ceil(bounds.x1*dpi/72))
            bottom = min(pixheight,math.ceil(bounds.y1*dpi/72))
            cropped = PNGViewport(annotated).crop(x,y,right-x,bottom-y)
            output.mkdir(parents=True,exist_ok=False,mode=0o700)
            (output/'original.png').write_bytes(original)
            (output/'highlighted.png').write_bytes(annotated)
            (output/'passage.png').write_bytes(cropped)
            marked.save(output/'highlighted-page.pdf')
        text_path = output/'page.txt'
        text_path.write_text('\n'.join(b['text'] for b in blocks)+'\n',encoding='utf-8')
        notes = [dict(start_line=match['line'],end_line=match['line'],label=label,note=note,
                      quote=match['quote'],kind='evidence')]
        (output/'annotations.json').write_text(json.dumps(notes,ensure_ascii=False,indent=2),encoding='utf-8')
        location = f'Slide {page_number}' if slides else f'PDF page {page_number}'
        doc = pg.make_document(str(text_path),str(output/'annotations.json'),title=f'{location}: {label}')
        doc['glossary'] = []
        doc['screenshot'] = read_screenshot(output/'highlighted.png')
        doc['original_screenshot'] = read_screenshot(output/'original.png')
        doc['detail_screenshot'] = read_screenshot(output/'passage.png')
        doc['evidence_region'] = dict(x=x,y=y,width=right-x,height=bottom-y,
            source_variant='annotated',source_sha256=doc['screenshot']['sha256'])
        doc['pdf_evidence'] = dict(page=page_number,page_count=len(pdf),sha256=hashlib.sha256(data).hexdigest(),
            document_kind='slides' if slides else 'pdf',
            initial_view='page',reader=True,
            requested_quote=quote,matched_quote=match['quote'],occurrence=match['occurrence'],
            match_count=match['match_count'],color=color,dpi=dpi,
            rectangles=[list(rect) for rect in rects],coordinates='unrotated PDF points',
            matching='case-sensitive; whitespace and Unicode ligatures normalized; line-ending hyphens joined; no OCR')
        if pptx:
            doc['pdf_evidence']['pptx'] = dict(path=str(pptx),sha256=hashlib.sha256(pptx.read_bytes()).hexdigest())
        from pdf_reader import store_pdf
        store_pdf(data)
        if source_url: source_url = urldefrag(source_url)[0]+f'#page={page_number}'
        citations = save_snapshot(doc,source_url=source_url)
        result = dict(citations=citations,output=str(output),
                      highlighted_pdf=str(output/'highlighted-page.pdf'),**doc['pdf_evidence'])
        (output/'result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action',required=True)
    cite = sub.add_parser('cite',help='Highlight a verified text passage in a selected PDF page')
    cite.add_argument('source',help='Local PDF or http(s) PDF URL')
    cite.add_argument('--page',type=int,required=True,help='One-based PDF page number')
    cite.add_argument('--quote',required=True,help='Exact supporting passage')
    cite.add_argument('--note',required=True,help='Agent-authored explanation of the passage')
    cite.add_argument('--label',default='Supporting passage')
    cite.add_argument('--source-url',help='Original URL when using a local downloaded PDF')
    cite.add_argument('--occurrence',type=int,help='Explicit one-based match if the phrase repeats')
    cite.add_argument('--color',choices=COLORS,default='yellow')
    cite.add_argument('--dpi',type=int,default=120)
    cite.add_argument('--slides',action='store_true',help='PDF exported from slides: open the full highlighted slide; keep the crop optional')
    cite.add_argument('--pptx',help='The .pptx the slides were exported from, so a click can open it and circle the evidence (with --slides)')
    cite.add_argument('-o','--output',required=True,help='New directory for evidence artifacts')
    cite.add_argument('--json',action='store_true',help='Print structured citation data (default)')
    skim=sub.add_parser('skim',help='Export a cited PDF with native highlights for Skim')
    skim.add_argument('citation',help='Saved PageGuide PDF or collection citation URL')
    skim.add_argument('-o','--output',required=True,help='New directory for the full annotated PDF and evidence notes')
    skim.add_argument('--open',action='store_true',help='Open the exported PDF at the cited page in Skim (macOS)')
    skim.add_argument('--json',action='store_true',help='Print structured export data (default)')
    deck=sub.add_parser('pptx',help='Circle a cited slide passage on a copy of its PowerPoint deck')
    deck.add_argument('citation',help='Saved slide citation URL (cited with --pptx)')
    deck.add_argument('-o','--output',required=True,help='New .pptx file for the marked copy')
    deck.add_argument('--open',action='store_true',help='Open the marked copy at the cited slide in PowerPoint (macOS)')
    args = parser.parse_args(argv)
    try:
        if args.action=='pptx':
            from herdr_integration import load_snapshot
            from pptx_evidence import mark_deck,open_powerpoint
            doc,index=load_snapshot(args.citation,verify_crop=False)
            result=mark_deck(doc,index,args.output)
            if args.open:open_powerpoint(result['pptx'],result['slide'])
        elif args.action=='skim':
            from herdr_integration import load_snapshot
            from skim_evidence import export_pdf,open_skim
            doc,index=load_snapshot(args.citation,verify_crop=False)
            result=export_pdf(doc,index,args.output)
            if args.open:open_skim(result['pdf'],result['page'])
        else:
            result = cite_pdf(args.source,args.page,args.quote,args.note,args.output,args.label,
                              args.source_url,args.occurrence,args.color,args.dpi,args.slides,args.pptx)
        print(json.dumps(result,ensure_ascii=True))
        return 0
    except (ValueError,OSError,RuntimeError) as exc:
        print('PDF evidence: '+str(exc),file=sys.stderr)
        return 2


if __name__=='__main__': raise SystemExit(main())

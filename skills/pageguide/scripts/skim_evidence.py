"""Export evidence as native PDF highlights and open the cited page in Skim."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from pdf_reader import load_pdf_bytes


SCRIPT = Path(__file__).with_name('skim.applescript')


def selected_sources(doc,index):
    """Select the cited PDF, retaining all its evidence in a collection."""
    from collection_model import selected_document
    if doc.get('kind')=='collection':
        selected,_=selected_document(doc,index)
        entries=[]
        for number,item in enumerate(doc['items'],1):
            source,annotation=selected_document(doc,number-1)
            entries.append((number,source,annotation))
    else:
        selected=doc
        entries=[(number,doc,number-1) for number in range(1,len(doc['annotations'])+1)]
    meta=selected.get('pdf_evidence')
    if not isinstance(meta,dict) or not isinstance(meta.get('sha256'),str):
        raise ValueError('Select a PDF citation to export to Skim.')
    digest=meta['sha256']
    entries=[entry for entry in entries if entry[1].get('pdf_evidence',{}).get('sha256')==digest]
    return selected,entries


def export_pdf(doc,index,output):
    """Create a full PDF copy with text preserved and native highlight notes.

    Re-match each cited quote against the hash-verified PDF. Coordinates from
    snapshot metadata are not trusted or used to paint unverified evidence.
    """
    try:import pymupdf as fitz
    except ImportError:
        raise ValueError('Skim export needs PyMuPDF in the PageGuide interpreter.') from None
    from pdf_evidence import COLORS,locate,text_blocks
    selected,entries=selected_sources(doc,index)
    data=load_pdf_bytes(selected['pdf_evidence']['sha256'])
    output=Path(output).expanduser().resolve()
    if output.exists():raise FileExistsError('Use a new Skim export directory; existing files are never overwritten.')
    notes=[];blocks={};seen=set()
    with fitz.open(stream=data,filetype='pdf') as pdf:
        if pdf.needs_pass:raise ValueError('Password-protected PDFs are not supported.')
        for number,source,annotation_index in entries:
            meta=source['pdf_evidence'];page_number=meta.get('page')
            if (type(page_number) is not int or not 1<=page_number<=len(pdf)
                    or meta.get('page_count')!=len(pdf)):
                raise ValueError('PDF evidence page does not match the saved document.')
            note=source['annotations'][annotation_index]
            quote=meta.get('requested_quote') or note.get('quote')
            if not isinstance(quote,str) or not quote:
                raise ValueError('Skim export requires an exact PDF evidence quote.')
            page=pdf[page_number-1]
            if page_number not in blocks:
                blocks[page_number]=text_blocks(page.get_text('words',flags=fitz.TEXTFLAGS_WORDS & ~fitz.TEXT_DEHYPHENATE))
            match=locate(blocks[page_number],quote,meta.get('occurrence'))
            if match['quote']!=note.get('quote'):
                raise ValueError('PDF passage does not match the saved citation quote.')
            key=(page_number,match['quote'],match['occurrence'])
            if key in seen:continue
            seen.add(key)
            boxes={}
            for word in match['words']:
                key=(word[5],word[6]);rect=fitz.Rect(word[:4])
                boxes[key]=boxes[key]|rect if key in boxes else rect
            rects=list(boxes.values())
            if any(not page.rect.contains(rect*page.rotation_matrix) for rect in rects):
                raise ValueError('PDF highlight is outside its page.')
            color=meta.get('color','yellow')
            if color not in COLORS:raise ValueError('Unsupported PDF highlight color.')
            mark=page.add_highlight_annot([rect.quad for rect in rects])
            mark.set_colors(stroke=COLORS[color]);mark.set_opacity(.45)
            mark.set_info(title='PageGuide',subject=f"[{number}] {note['label']}",
                content=f"[{number}] {note['label']}\n\n{note['note']}\n\nExact quote: {match['quote']}")
            mark.update()
            notes.append(dict(number=number,page=page_number,label=note['label'],
                              note=note['note'],quote=match['quote'],color=color))
        if not notes:raise ValueError('No PDF evidence to export.')
        # Evidence bookmarks supplement the original outline; no extra pages
        # are inserted, so citation page numbers remain valid.
        toc=pdf.get_toc()+[[1,'PageGuide evidence',selected['pdf_evidence']['page']]]
        toc.extend([2,f"[{note['number']}] {note['label']}",note['page']] for note in notes)
        pdf.set_toc(toc)
        output.mkdir(parents=True,mode=0o700)
        pdf_path=output/'pageguide-highlighted.pdf'
        pdf.save(pdf_path,garbage=3,deflate=True)
        result=dict(pdf=str(pdf_path),page=selected['pdf_evidence']['page'],page_count=len(pdf),
                    source_sha256=hashlib.sha256(data).hexdigest(),highlights=notes)
    (output/'evidence.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    shutil.copyfile(SCRIPT,output/'open-in-skim.applescript')
    (output/'README.txt').write_text(
        'Open pageguide-highlighted.pdf in Skim to see native highlights.\n'
        'The complete PDF text and pages are preserved. The original is unchanged.\n'
        'The PageGuide evidence bookmarks and highlight notes identify the sources.\n\n'
        'On your Mac, from this folder, jump to the selected citation with:\n'
        f'osascript open-in-skim.applescript "$PWD/pageguide-highlighted.pdf" {result["page"]}\n',
        encoding='utf-8')
    return result


def open_skim(path,page):
    if sys.platform!='darwin':
        raise ValueError('Opening Skim requires macOS. The highlighted PDF can still be exported on this machine.')
    executable=shutil.which('osascript')
    if not executable:raise ValueError('macOS osascript was not found.')
    path=Path(path).expanduser().resolve()
    if not path.is_file() or type(page) is not int or page<1:
        raise ValueError('Opening Skim requires an existing PDF and a positive page number.')
    try:
        result=subprocess.run([executable,str(SCRIPT),str(path),str(page)],
                              capture_output=True,text=True,timeout=30)
    except subprocess.TimeoutExpired:
        raise ValueError('Skim did not respond within 30 seconds. Check the macOS Automation permission prompt.') from None
    if result.returncode:
        raise ValueError('Could not open Skim. Install Skim and allow Automation if macOS asks. '+result.stderr.strip()[:1000])


class SkimBridge:
    """Reuse a PDF copy within one pane; changing citations only changes page."""
    def __init__(self):self.exports={}

    def open(self,doc,index):
        import tempfile
        from herdr_integration import storage_dir
        if sys.platform!='darwin':raise ValueError('Open in Skim is available on macOS.')
        selected,_=selected_sources(doc,index)
        key=selected['pdf_evidence']['sha256']
        if key not in self.exports:
            root=storage_dir()/'skim-exports';root.mkdir(parents=True,exist_ok=True,mode=0o700)
            output=Path(tempfile.mkdtemp(prefix='evidence-',dir=root))/'pdf'
            self.exports[key]=export_pdf(doc,index,output)
        result=self.exports[key]
        open_skim(result['pdf'],selected['pdf_evidence']['page'])
        return dict(result,page=selected['pdf_evidence']['page'])

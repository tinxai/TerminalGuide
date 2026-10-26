"""Local, lazy PDF page reading inside the evidence canvas.

The original PDF is stored once by content hash. Citations keep their embedded
evidence images; browsing never fetches a URL or opens a path from source text.
"""
from collections import OrderedDict
import base64
import hashlib
import math
import os
from pathlib import Path
import re
import tempfile

from evidence_image import KittyImage, MAX_IMAGE_PIXELS, png_size

MAX_PDF_BYTES = 64 * 1024 * 1024


def document_path(digest):
    from herdr_integration import storage_dir
    if not isinstance(digest,str) or not re.fullmatch(r'[0-9a-f]{64}',digest):
        raise ValueError('Invalid saved PDF hash.')
    root=storage_dir()/'pdf-documents'
    if root.is_symlink():raise ValueError('Saved PDF directory must not be a symbolic link.')
    return root/(digest+'.pdf')


def load_pdf_bytes(digest):
    path=document_path(digest)
    if path.is_symlink():raise ValueError('Saved PDF must not be a symbolic link.')
    try:
        with path.open('rb') as stream:data=stream.read(MAX_PDF_BYTES+1)
    except FileNotFoundError:
        raise ValueError('Saved PDF is missing. Regenerate this citation to enable document browsing.') from None
    if len(data)>MAX_PDF_BYTES or not data.startswith(b'%PDF') or hashlib.sha256(data).hexdigest()!=digest:
        raise ValueError('Saved PDF hash does not match its document.')
    return data


def store_pdf(data):
    if len(data)>MAX_PDF_BYTES or not data.startswith(b'%PDF'):
        raise ValueError('Saved PDF must be no larger than 64 MiB.')
    digest=hashlib.sha256(data).hexdigest()
    path=document_path(digest)
    path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    # Link a complete private temporary file atomically. Parallel citations do
    # not overwrite an existing blob or expose partially written document data.
    fd,temp=tempfile.mkstemp(prefix='.pdf-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(data)
        try:os.link(temp,path)
        except FileExistsError:load_pdf_bytes(digest)
    finally:Path(temp).unlink()
    return digest


def available(doc):
    meta=doc.get('pdf_evidence')
    return isinstance(meta,dict) and meta.get('reader') is True


def validate_metadata(doc):
    if not available(doc):return
    meta=doc['pdf_evidence']
    if not isinstance(meta.get('sha256'),str) or not re.fullmatch(r'[0-9a-f]{64}',meta['sha256']):
        raise ValueError('Invalid PDF reader document hash.')
    page,count,dpi=meta.get('page'),meta.get('page_count'),meta.get('dpi')
    if (type(page) is not int or type(count) is not int or not 1<=page<=count<=100000
            or type(dpi) is not int or not 72<=dpi<=180):
        raise ValueError('Invalid PDF reader page metadata.')


def current_page(doc,state):
    return state.pdf_page or doc['pdf_evidence']['page']


def image_record(data):
    width,height=png_size(data)
    return dict(mime='image/png',width=width,height=height,
                sha256=hashlib.sha256(data).hexdigest(),png_base64=base64.b64encode(data).decode('ascii'))


class PDFNavigator:
    """Render only requested pages; retain at most two page image groups."""
    def __init__(self,collection=None):
        self.collection=collection
        self.pdf=None;self.digest=None
        self.cache=OrderedDict()

    def open(self,doc):
        meta=doc['pdf_evidence'];digest=meta.get('sha256')
        if self.pdf is not None and digest==self.digest:return self.pdf
        try:import pymupdf
        except ImportError:
            raise ValueError('PDF browsing needs PyMuPDF in the evidence pane interpreter; install with --image-python pointing to the PDF environment.') from None
        data=load_pdf_bytes(digest)
        pdf=pymupdf.open(stream=data,filetype='pdf')
        if pdf.needs_pass or len(pdf)!=meta.get('page_count'):
            pdf.close();raise ValueError('Saved PDF page count does not match its citation.')
        if self.pdf is not None:self.pdf.close()
        self.pdf=pdf;self.digest=digest
        return pdf

    def marks(self,doc,page):
        sources=([entry['snapshot'] for entry in self.collection.doc['documents']]
                 if self.collection else [doc])
        marks=[];seen=set()
        for source in sources:
            meta=source.get('pdf_evidence',{})
            if meta.get('sha256')!=doc['pdf_evidence'].get('sha256') or meta.get('page')!=page:continue
            rectangles=meta.get('rectangles',[])
            if not isinstance(rectangles,list) or len(rectangles)>10000:
                raise ValueError('Invalid PDF highlight coordinates.')
            for rect in rectangles:
                if (not isinstance(rect,list) or len(rect)!=4
                        or any(type(v) not in (int,float) or not math.isfinite(v) for v in rect)):
                    raise ValueError('Invalid PDF highlight coordinates.')
                color=meta.get('color','yellow')
                key=(tuple(rect),color)
                if key not in seen:marks.append(key);seen.add(key)
        return marks

    def render(self,doc,page_number):
        pdf=self.open(doc)
        import pymupdf as fitz
        from pdf_evidence import COLORS
        if type(page_number) is not int or not 1<=page_number<=len(pdf):
            raise ValueError('PDF page is outside the document.')
        dpi=doc['pdf_evidence'].get('dpi',120)
        if type(dpi) is not int or not 72<=dpi<=180:raise ValueError('Invalid PDF reading resolution.')
        marks=self.marks(doc,page_number)
        key=(self.digest,page_number,dpi,tuple(marks))
        if key in self.cache:
            self.cache.move_to_end(key);return self.cache[key]
        page=pdf[page_number-1]
        if math.ceil(page.rect.width*dpi/72)*math.ceil(page.rect.height*dpi/72)>MAX_IMAGE_PIXELS:
            raise ValueError('PDF page exceeds 32 megapixels at this resolution.')
        with fitz.open() as rendered:
            rendered.insert_pdf(pdf,from_page=page_number-1,to_page=page_number-1)
            target=rendered[0]
            original=target.get_pixmap(dpi=dpi,colorspace=fitz.csRGB,alpha=False).tobytes('png')
            for coords,color in marks:
                if (len(coords)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) for v in coords)
                        or color not in COLORS):raise ValueError('Invalid PDF highlight coordinates.')
                rect=fitz.Rect(coords)
                if rect.is_empty or not target.rect.contains(rect*target.rotation_matrix):
                    raise ValueError('PDF highlight lies outside its page.')
                mark=target.add_highlight_annot(rect.quad)
                mark.set_colors(stroke=COLORS[color]);mark.set_opacity(.45);mark.update()
            target=rendered.reload_page(target)
            marked=target.get_pixmap(dpi=dpi,colorspace=fitz.csRGB,alpha=False).tobytes('png')
        images={}
        try:
            images['annotated']=KittyImage(image_record(marked))
            images['original']=KittyImage(image_record(original))
        except Exception:
            for image in images.values():image.close()
            raise
        self.cache[key]=images
        while len(self.cache)>2:
            _,old=self.cache.popitem(last=False)
            for image in old.values():image.close()
        return images

    def graphics(self,doc,state,saved):
        if not available(doc) or current_page(doc,state)==doc['pdf_evidence']['page']:return saved
        return self.render(doc,current_page(doc,state))

    def action(self,action,doc,state,images_enabled=True):
        if not available(doc):return False
        if action=='e':
            state.pdf_page=0
            state.crop=False;state.original=False
            state.zoom,state.pan_x,state.pan_y=1.0,.5,.5
            state.status='Returned to the cited passage on its full page.'
            return True
        if action not in ('{','}'):return False
        if not images_enabled:
            state.status='PDF page browsing needs terminal images enabled.';return True
        page=current_page(doc,state)+(1 if action=='}' else -1)
        if not 1<=page<=doc['pdf_evidence']['page_count']:
            state.status='Last PDF page.' if action=='}' else 'First PDF page.';return True
        # Resolve the source and page before changing state, so failures leave
        # the currently verified evidence visible.
        if page!=doc['pdf_evidence']['page']:self.render(doc,page)
        state.pdf_page=page
        state.crop=False;state.original=False;state.focus='image'
        state.zoom,state.pan_x,state.pan_y=1.0,.5,.5
        state.status='Reading the document. E returns to the cited evidence; T shows cited text.'
        return True

    def close(self):
        for images in self.cache.values():
            for image in images.values():image.close()
        self.cache.clear()
        if self.pdf is not None:self.pdf.close();self.pdf=None

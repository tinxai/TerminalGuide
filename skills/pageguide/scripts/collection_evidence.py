"""Answer, evidence index and selected PDF/web capture in one terminal pane.

Reuse the image viewer, annotation cards and code-workspace tab layout. Only
two source image groups are retained in the terminal cache; view state persists.
"""
from collections import OrderedDict
import os
import textwrap
from urllib.parse import urlsplit

from annotation_card import draw_annotation_card,CHROME_ROWS
from collection_model import selected_document
from code_style import init_code_palette
from workspace_evidence import file_tabs


class CollectionSession:
    def __init__(self,doc,index):
        from web_evidence import WebState,initial_crop
        self.doc=doc;self.active=index
        self.views=[WebState(index=item['annotation'],details=True,tab='answer',focus='details',
            crop=initial_crop(doc['documents'][item['document']]['snapshot']))
            for item in doc['items']]
        self.verified={doc['items'][index]['document']}
        self.cache=OrderedDict();self.marks=['unread']*len(doc['items'])
        self.colors={};self.clicks=[];self.rail_top=0;self.copied=None;self.pending_text=False
        self.answer_seen=set()
        self.indices={item['id']:i for i,item in enumerate(doc['items'])}

    @property
    def state(self): return self.views[self.active]

    @property
    def source(self): return selected_document(self.doc,self.active)[0]

    def select(self,index):
        from herdr_integration import validate_snapshot
        index%=len(self.doc['items'])
        item=self.doc['items'][index]
        if item['document'] not in self.verified:
            validate_snapshot(self.doc['documents'][item['document']]['snapshot'],item['annotation'])
            self.verified.add(item['document'])
        self.active=index

    def graphics(self):
        from evidence_image import KittyImage
        if os.environ.get('PAGEGUIDE_IMAGES')=='off': return {}
        key=self.doc['items'][self.active]['document']
        if key not in self.cache:
            images={}
            try:
                for field,name in [('screenshot','annotated'),('original_screenshot','original'),('detail_screenshot','crop')]:
                    if self.source.get(field): images[name]=KittyImage(self.source[field])
            except Exception:
                for image in images.values(): image.close()
                raise
            self.cache[key]=images
        self.cache.move_to_end(key)
        while len(self.cache)>2:
            _,old=self.cache.popitem(last=False)
            for image in old.values(): image.close()
        return self.cache[key]

    def close(self):
        for images in self.cache.values():
            for image in images.values(): image.close()
        self.cache.clear()

    def init_colors(self,curses):
        self.colors=init_code_palette(curses)[0]

    def color(self,index): return self.colors.get(index%6+1,0)

    def location(self,index):
        from web_evidence import is_slide
        source,_=selected_document(self.doc,index)
        pdf=source.get('pdf_evidence')
        if is_slide(source):return f"Slide {pdf.get('page', '?')}"
        if isinstance(pdf,dict) and type(pdf.get('page')) is int and pdf['page']>0:return f"PDF page {pdf['page']}"
        return urlsplit(source.get('source_url','')).hostname or 'Saved text'

    def tabs(self,width):
        files=[dict(title=self.location(i)+': '+item['label'][:18],path=item['id'])
               for i,item in enumerate(self.doc['items'])]
        return file_tabs({'files':files},self.active,width)

    def register(self,x,y,width,height,target):
        self.clicks.append(dict(x=x,y=y,width=width,height=height,target=target))

    def click(self,x,y):
        for hit in reversed(self.clicks):
            if hit['x']<=x<hit['x']+hit['width'] and hit['y']<=y<hit['y']+hit['height']:
                if hit['target']=='copy': self.copy()
                else: self.select(hit['target'])
                return True
        return False

    def draw_rail(self,put,box,curses):
        y,x,rows,cols=box
        put(y,x,'EVIDENCE',width=cols,attr=curses.A_BOLD)
        capacity=max(1,(rows-1)//2)
        if self.active<self.rail_top:self.rail_top=self.active
        if self.active>=self.rail_top+capacity:self.rail_top=self.active-capacity+1
        for offset,index in enumerate(range(self.rail_top,min(len(self.doc['items']),self.rail_top+capacity))):
            row=y+1+offset*2
            mark={'unread':' ','reviewed':'✓','flagged':'!'}[self.marks[index]]
            label=f"[{index+1}] {mark} {self.doc['items'][index]['label']}"
            attr=self.color(index)|(curses.A_REVERSE if index==self.active else curses.A_BOLD)
            put(row,x,label,width=cols,attr=attr)
            if row+1<y+rows:put(row+1,x,'    '+self.location(index),width=cols,attr=curses.A_DIM)
            self.register(x,row,cols,min(2,y+rows-row),index)
        for row in range(y,y+rows):put(row,x+cols,'│',width=1,attr=curses.A_DIM)

    def rows(self,tab,width):
        rows=[];anchor=0
        def paragraph(text,prefix=''):
            for i,line in enumerate(textwrap.wrap(text,max(1,width-len(prefix))) or ['']):
                rows.append(((prefix if i==0 else ' '*len(prefix))+line,[]))
        if tab=='answer':
            current=self.doc['items'][self.active]['id']
            found=False
            for claim in self.doc['answer']:
                if current in claim['evidence'] and not found:anchor=len(rows);found=True
                paragraph(claim['text'],'▶ ' if current in claim['evidence'] else '  ')
                line='Sources: ';hits=[]
                for key in claim['evidence']:
                    index=self.indices[key];label=f'[{index+1}]'
                    if len(line)+len(label)>width and hits:
                        rows.append((line,hits));line='';hits=[]
                    hits.append((len(line),len(label),index));line+=label+' '
                rows.append((line,hits));rows.append(('',[]))
        elif tab=='evidence':
            for i,item in enumerate(self.doc['items']):
                start=len(rows)
                paragraph(f"[{i+1}] {item['label']}",'▶ ' if i==self.active else '  ')
                paragraph(self.location(i),'  ')
                for row in range(start,len(rows)):
                    rows[row]=(rows[row][0],[(0,width,i)])
                rows.append(('',[]))
        elif tab=='text':
            note=self.source['annotations'][self.state.index]
            for number,line in enumerate(self.source['lines'],1):
                selected=note['start_line']<=number<=note['end_line']
                if number==note['start_line']:anchor=len(rows)
                paragraph(line,'> ' if selected else '  ')
        elif tab=='summary':
            note=self.source['annotations'][self.state.index]
            for line in (note['note'],'','Quote:',note.get('quote') or '(No quote)'):
                paragraph(line)
        else:
            for line in ['A: answer and clickable source numbers. L: all evidence.',
                         'Click an evidence tab, left list entry or source number to inspect it.',
                         'N/P or [/] follows evidence across PDFs and websites.',
                         'For saved PDF documents: Page Up/Down (image focus) or { / } browses pages; E returns to cited evidence.',
                         'S: annotation card. T: captured source text. R: reviewed. F: flag. Y: copy.',
                         'Each item keeps its own zoom, crop, original comparison and reading position.',
                         'V: full image; C: crop; O: original; +/-: zoom; D: details; Q: close.',
                         'The answer is agent-authored. Supporting captures are saved evidence, not live pages.']:
                paragraph(line);rows.append(('',[]))
        return rows,anchor

    def draw_panel(self,put,box,curses):
        y,x,rows,width=box;state=self.state
        if state.tab=='summary' and rows>=CHROME_ROWS+3:
            note=self.source['annotations'][state.index]
            text=note['note']+'\n\nQuote: '+(note.get('quote') or '(No quote)')
            lines=[line for p in text.splitlines() for line in (textwrap.wrap(p,max(1,width-6)) or [''])]
            capacity=max(1,rows-CHROME_ROWS-1)
            state.scroll=max(0,min(state.scroll,max(0,len(lines)-capacity)))
            hit=draw_annotation_card(put,y,x,width,self.active+1,self.doc['items'][self.active]['label'],
                lines[state.scroll:state.scroll+capacity],self.color(self.active)|curses.A_BOLD,
                button_attr=curses.A_REVERSE,copied=self.copied==self.active)
            self.register(hit['x'],hit['copy_row'],hit['width'],1,'copy')
            return
        content,anchor=self.rows(state.tab,width)
        if state.tab=='answer' and self.active not in self.answer_seen:
            state.scroll=anchor;self.answer_seen.add(self.active)
        if self.pending_text and state.tab=='text':state.scroll=max(0,anchor-2);self.pending_text=False
        state.scroll=max(0,min(state.scroll,max(0,len(content)-rows)))
        for offset,(line,hits) in enumerate(content[state.scroll:state.scroll+rows]):
            row=y+offset
            put(row,x,line,width=width,attr=curses.A_BOLD if line.startswith('▶') else 0)
            for col,size,target in hits:
                put(row,x+col,line[col:col+size],width=size,attr=self.color(target)|curses.A_BOLD|curses.A_UNDERLINE)
                self.register(x+col,row,size,1,target)

    def copy(self):
        from herdr_integration import annotation_copy_text,copy_to_clipboard
        note=dict(self.source['annotations'][self.state.index],label=self.doc['items'][self.active]['label'])
        body=annotation_copy_text(dict(self.source,annotations=[note]),0,number=self.active+1)
        if self.source.get('source_url'):body+='\nSource: '+self.source['source_url']
        copy_to_clipboard(body)
        self.copied=self.active;self.state.status='Copied explanation and source evidence.'

    def action(self,action):
        if action in ('n','p','[',']'):
            self.select(self.active+(1 if action in ('n',']') else -1))
        elif action in ('a','l'):
            self.state.details=True;self.state.focus='details'
            self.state.tab='answer' if action=='a' else 'evidence';self.state.scroll=0
        elif action in ('r','f'):
            mark='reviewed' if action=='r' else 'flagged'
            self.marks[self.active]='unread' if self.marks[self.active]==mark else mark
            self.state.status=f'Evidence {self.active+1}: {self.marks[self.active]}.'
        elif action=='y':self.copy()
        else:
            if action=='t':self.pending_text=True
            return False
        return True


def view_collection(doc,index):
    from web_evidence import run_web
    from terminal_ui import run_terminal
    session=CollectionSession(doc,index)
    try:
        run_terminal(lambda screen:run_web(screen,session.source,session.state,session.graphics(),collection=session))
    finally:session.close()

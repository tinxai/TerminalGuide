"""Website evidence workspace: persistent screenshot with optional reading panel."""
from dataclasses import dataclass
import os
import sys
import textwrap

import evidence_image
from pdf_reader import PDFNavigator,available as pdf_available,current_page
from terminal_ui import run_terminal


@dataclass
class WebState:
    index: int = 0
    details: bool = False
    tab: str = 'summary'
    focus: str = 'image'
    scroll: int = 0
    zoom: float = 1.0
    pan_x: float = .5
    pan_y: float = .5
    original: bool = False
    crop: bool = False
    status: str = ''
    pdf_page: int = 0
    frame: int = 0
    playing: bool = True
    delay: int = 600


def is_slide(doc):
    pdf = doc.get('pdf_evidence')
    return isinstance(pdf,dict) and pdf.get('document_kind')=='slides'


def initial_crop(doc):
    """New PDF citations start fitted to the page; legacy captures keep their view."""
    meta=doc.get('pdf_evidence')
    full=isinstance(meta,dict) and meta.get('initial_view')=='page'
    return bool(doc.get('detail_screenshot')) and not (is_slide(doc) or full)


def toolbar(width, multiple, original, crop=False, collection=False, pdf=False, skim=False):
    buttons=[('v','Image'),('0','Fit'),('+','Zoom +'),('-','Zoom -')]
    if collection: buttons=[('a','Answer'),('l','Evidence')]+buttons
    if pdf: buttons=[('{','Prev page'),('}','Next page'),('e','Cited page')]+buttons
    if skim: buttons=[('x','Skim')]+buttons
    if original: buttons.append(('o','Original'))
    if crop: buttons.append(('c','Crop'))
    buttons += [('d','Details'),('?','Help')]
    if multiple: buttons += [('p','Prev'),('n','Next')]
    buttons.append(('q','Close'))
    row,col,hits=2,0,[]
    for key,label in buttons:
        caption=f'[{key.upper()} {label}]' if key.isalpha() else f'[{label}]'
        if col and col+len(caption)>width-1: row,col=row+1,0
        hits.append(dict(action=key,row=row,col=col,width=len(caption),caption=caption))
        col+=len(caption)+1
    return hits,row+2


def workspace_layout(height, width, body_top, details, has_image=True, collection=False):
    """Details consume a side panel or small drawer; an existing image keeps a canvas."""
    if collection:
        rail_width=27 if width>=135 else 0
        offset=rail_width+1 if rail_width else 0
        result=workspace_layout(height,width-offset,body_top,details,has_image)
        for key in ('image','details'):
            if result[key]:
                y,x,rows,cols=result[key];result[key]=(y,x+offset,rows,cols)
        result['evidence']=(body_top,0,max(1,height-body_top-2),rail_width) if rail_width else None
        return result
    rows=max(1,height-body_top-2)
    if not has_image:
        return dict(image=None,details=(body_top,0,rows,width-1),vertical=False)
    image=(body_top,0,rows,width-1)
    panel=None
    vertical=False
    if details:
        if width>=100:
            panel_width=min(44,max(32,width//3))
            panel=(body_top,width-panel_width,rows,panel_width-1)
            image=(body_top,0,rows,width-panel_width-2)
            vertical=True
        elif rows>=8:
            panel_rows=min(7,max(3,rows//3))
            panel=(height-2-panel_rows,0,panel_rows,width-1)
            image=(body_top,0,rows-panel_rows-1,width-1)
        else:
            # Keep a visible image even at the minimum supported height.
            panel=(height-4,0,2,width-1)
            image=(body_top,0,max(1,rows-3),width-1)
    return dict(image=image,details=panel,vertical=vertical)


def detail_lines(doc,state,width):
    a=doc['annotations'][state.index]
    if state.tab=='text':
        return [('> ' if a['start_line']<=i<=a['end_line'] else '  ')+line
                for i,line in enumerate(doc['lines'],1)]
    if state.tab=='help':
        paragraphs=['This is a full slide exported to PDF, with verified text highlights.' if is_slide(doc) else 'This is a saved PDF page.' if doc.get('pdf_evidence') else 'This is a saved webpage, not a live browser.',
                    'The screenshot stays on screen while you read details.',
                    'V Image: restore the full image and reset zoom.',
                    '+/-: zoom. Arrow keys or mouse wheel pan a zoomed image.',
                    'D Details: show or hide the reading panel.',
                    'T Text / S Summary: change only the details panel.',
                    'Tab: move keyboard focus between image and details.',
                    'O Original: compare the original and annotated image.',
                    'C Crop: inspect the saved pixel region; V returns to the full image.',
                    'Space: play or pause an animated capture.',
                    'Left/Right or , .: step frames. [ and ]: slower / faster.',
                    'N/P: choose another citation from this snapshot.',
                    'Clicking the screenshot does not navigate the live site.',
                    'Q or Escape: close the evidence pane.']
        if pdf_available(doc):
            paragraphs += ['Page Up/Down (image focus) or { / }: previous/next PDF page.',
                           'E Cited page: return to the full page containing this citation.',
                           'T Text always shows the cited passage, even while browsing another page.',
                           'Document pages are rendered locally; hyperlinks and scripts are not executed.']
            if sys.platform=='darwin':paragraphs+=['X Skim: open a full PDF copy with native evidence highlights in Skim.']
    else:
        paragraphs=[a['label'],'',a['note'],'','Quoted evidence:',a.get('quote') or '(No quote recorded)',
                    '', ('Document: ' if doc.get('pdf_evidence') else 'Website: ')+(doc.get('source_url') or doc['path']),
                    'Saved: '+doc['captured_at'],
                    'Saved images and extracted PDF text remain available after the document closes.' if doc.get('pdf_evidence') else 'Saved screenshots and captured text remain available after the browser closes.']
        if doc.get('evidence_region'):
            r=doc['evidence_region']
            paragraphs += [f"Crop: x={r['x']}, y={r['y']}, width={r['width']}, height={r['height']} source pixels.",
                           'C shows the crop; V returns to the full image.']
    result=[]
    for text in paragraphs: result.extend(textwrap.wrap(text,max(1,width)) or [''])
    return result


def apply_action(state,action,doc,has_original):
    """Web actions never replace the image with a code/source view."""
    if action in ('v','i','e'):
        state.details=False;state.focus='image'
        state.crop=False
        if doc.get('pdf_evidence'): state.original=False
        state.zoom,state.pan_x,state.pan_y=1.0,.5,.5
        state.status='Image restored. D opens details beside it.'
    elif action=='0':
        state.zoom,state.pan_x,state.pan_y=1.0,.5,.5
        state.status='Screenshot fitted to the canvas.'
    elif action in ('+','-'):
        state.zoom=max(1.0,min(8.0,state.zoom*(1.4 if action=='+' else 1/1.4)))
        state.focus='image'
    elif action=='d':
        state.details=not state.details
        if not state.details: state.focus='image'
    elif action in ('s','t','?'):
        state.details=True;state.focus='details'
        state.tab={'s':'summary','t':'text','?':'help'}[action]
        state.scroll=max(0,doc['annotations'][state.index]['start_line']-3) if action=='t' else 0
    elif action=='tab':
        if state.details: state.focus='details' if state.focus=='image' else 'image'
        else: state.status='D opens details. The image stays on screen.'
    elif action=='o':
        state.crop=False
        if has_original: state.original=not state.original
        else: state.status='This snapshot has no separate original image.'
    elif action=='c':
        if doc.get('detail_screenshot'):
            state.pdf_page=0
            state.crop=not state.crop;state.original=False;state.focus='image'
            state.zoom,state.pan_x,state.pan_y=1.0,.5,.5
        else: state.status='This snapshot has no saved pixel crop.'
    elif action in ('n','p'):
        state.index=(state.index+(1 if action=='n' else -1))%len(doc['annotations'])
        state.scroll=max(0,doc['annotations'][state.index]['start_line']-3) if state.tab=='text' else 0
    else:
        state.status='Use the toolbar; V restores the image and ? opens help.'


def view_web(doc,index):
    graphics={}
    frames=[]
    try:
        if doc.get('screenshot') and os.environ.get('PAGEGUIDE_IMAGES')!='off':
            graphics['annotated']=evidence_image.KittyImage(doc['screenshot'])
            if doc.get('original_screenshot'): graphics['original']=evidence_image.KittyImage(doc['original_screenshot'])
            if doc.get('detail_screenshot'): graphics['crop']=evidence_image.KittyImage(doc['detail_screenshot'])
            frames=[evidence_image.KittyImage(frame) for frame in doc.get('frames') or []]
        state=WebState(index=index,crop='crop' in graphics and initial_crop(doc),playing=bool(frames),
                       delay=int(doc.get('frame_delay_ms') or 600))
        run_terminal(lambda screen: run_web(screen,doc,state,graphics,frames=frames))
    finally:
        for image in graphics.values(): image.close()
        for image in frames: image.close()


def run_web(screen,doc,state,graphics,collection=None,frames=()):
    navigator=PDFNavigator(collection)
    try:
        return _run_web(screen,doc,state,graphics,collection,navigator,frames)
    finally:navigator.close()


def _run_web(screen,doc,state,graphics,collection,navigator,frames):
    import curses
    from skim_evidence import SkimBridge
    skim=SkimBridge()
    try: curses.curs_set(0)
    except curses.error: pass
    screen.keypad(True)
    # Normal operation blocks on input. Only the first idle frame has a bounded
    # replay so an overlay that attaches after its first PTY output recovers.
    screen.timeout(-1)
    try: curses.mousemask(curses.ALL_MOUSE_EVENTS)
    except curses.error: pass
    if collection: collection.init_colors(curses)
    previous=None
    startup_replay=True
    force_upload=False
    base_graphics=graphics
    def put(row,col,text,width=None,attr=0):
        h,w=screen.getmaxyx()
        if 0<=row<h and 0<=col<w-1:
            try: screen.addnstr(row,col,text,min(width if width is not None else w,w-col-1),attr)
            except curses.error: pass
    while True:
        if collection:
            doc,state,graphics=collection.source,collection.state,collection.graphics()
            collection.clicks=[]
        saved_graphics=graphics
        if not collection:
            # The next iteration must start with the immutable citation images,
            # not the graphics for the last browsed document page.
            saved_graphics=base_graphics
        if graphics and os.environ.get('PAGEGUIDE_IMAGES')!='off':
            try:graphics=navigator.graphics(doc,state,saved_graphics)
            except (ValueError,OSError,RuntimeError) as exc:
                state.pdf_page=0;graphics=saved_graphics
                state.status='PDF reading unavailable: '+str(exc)
        screen.erase()
        h,w=screen.getmaxyx()
        if h<(14 if collection else 12) or w<40:
            if previous: previous[0].hide();previous=None
            put(0,0,'Resize to 40x14 for answer evidence; Q closes.' if collection else 'Resize to 40x12 for web evidence; Q closes.')
            screen.refresh()
            screen.timeout(-1)
            if screen.getch() in (ord('q'),ord('Q'),27): return
            continue
        a=doc['annotations'][state.index]
        evidence_kind = 'ANSWER' if collection else 'SLIDE' if is_slide(doc) else 'PDF' if doc.get('pdf_evidence') else 'WEB'
        heading=(f"[{collection.active+1}/{len(collection.doc['items'])}] "+collection.doc['title'] if collection
                 else f"[{state.index+1}/{len(doc['annotations'])}] {a['label']}")
        put(0,0,f"PAGEGUIDE / {evidence_kind} EVIDENCE  "+heading,attr=curses.A_BOLD)
        put(1,0,doc.get('source_url') or doc['path'],attr=curses.A_DIM)
        hits,body_top=toolbar(w,len(collection.doc['items'])>1 if collection else len(doc['annotations'])>1,
                             'original' in graphics,'crop' in graphics,bool(collection),pdf_available(doc),
                             pdf_available(doc) and sys.platform=='darwin')
        for hit in hits: put(hit['row'],hit['col'],hit['caption'],attr=curses.A_REVERSE)
        if collection:
            for tab in collection.tabs(w-1):
                put(body_top-1,tab['col'],tab['label'],width=tab['width'],
                    attr=collection.color(tab['file'])|(curses.A_REVERSE if tab['file']==collection.active else curses.A_DIM))
                collection.register(tab['col'],body_top-1,tab['width'],1,tab['file'])
            body_top+=1
        if state.crop:
            current=graphics.get('crop')
            variant='Crop'
        elif frames and not state.original:
            state.frame%=len(frames)
            current=frames[state.frame]
            variant=f'Frame {state.frame+1}/{len(frames)} {"PLAY" if state.playing else "PAUSE"}'
        else:
            current=graphics.get('original' if state.original else 'annotated')
            variant='Original' if state.original else 'Annotated' if 'original' in graphics else 'Screenshot'
        if is_slide(doc):
            if not state.crop: variant='Full slide (original)' if state.original else 'Full slide (highlighted)'
            pdf=doc['pdf_evidence']
            variant=f"Slide {pdf.get('page', '?')}/{pdf.get('page_count', '?')} | "+variant
        if pdf_available(doc):
            meta=doc['pdf_evidence'];page=current_page(doc,state)
            kind='Slide' if is_slide(doc) else 'PDF page'
            variant=f"{kind} {page}/{meta['page_count']} | "+('Crop' if state.crop else 'Original' if state.original else 'Full page (highlighted)' if page==meta['page'] else 'Full page')
            if page!=meta['page']:variant+=f" | cited page {meta['page']} (E)"
        metadata=f"{variant} | Zoom {state.zoom:.1f}x | Saved {doc['captured_at'][:19]} UTC"
        if not current: metadata='Images disabled by PAGEGUIDE_IMAGES=off' if doc.get('screenshot') else 'No screenshot was captured; saved webpage text is available below.'
        put(body_top-1,0,metadata,attr=curses.A_DIM)
        layout=workspace_layout(h,w,body_top,state.details,bool(current),bool(collection))
        if collection and layout.get('evidence'):collection.draw_rail(put,layout['evidence'],curses)
        panel=layout['details'];panel_tabs=[]
        if panel:
            y,x,rows,cols=panel
            if layout['vertical']:
                for row in range(y,h-2): put(row,x-1,'|',attr=curses.A_DIM)
            col=x
            choices=[('a','Answer'),('s','Note'),('t','Text'),('l','List')] if collection else [('s','Summary'),('t','Text'),('?','Help')]
            for key,name in choices:
                caption=f'[{name}]' if state.tab=={'a':'answer','s':'summary','t':'text','?':'help','l':'evidence'}[key] else ' '+name+' '
                put(y,col,caption,width=max(0,x+cols-col),attr=curses.A_BOLD)
                panel_tabs.append(dict(action=key,row=y,col=col,width=len(caption)))
                col+=len(caption)+1
            if collection:
                collection.draw_panel(put,(y+1,x,max(1,rows-1),cols),curses)
            else:
                lines=detail_lines(doc,state,cols)
                state.scroll=max(0,min(state.scroll,max(0,len(lines)-max(1,rows-1))))
                for row,line in enumerate(lines[state.scroll:state.scroll+max(1,rows-1)],y+1):
                    put(row,x,line,width=cols)
        animating_view=bool(frames) and not state.original and not state.crop
        if animating_view:
            hint='Animated evidence. Space play/pause; left/right step frames; [ ] speed.'
        elif current:
            hint='Screenshot stays visible. V Image resets it; D toggles details.'
        else:
            hint='Saved text only: no image is available in this viewer.'
        put(h-2,0,state.status or hint,attr=curses.A_DIM)
        if collection:
            footer='N/P evidence | A answer | S note | R/F review | Tab focus: '+state.focus+' | Q/Esc close'
        elif animating_view:
            footer='Space play/pause | </> step frame | [ ] speed | Q/Esc close'
        else:
            footer='+/- Zoom | arrows pan | Tab focus: '+state.focus+' | Q/Esc close'
        put(h-1,0,footer,attr=curses.A_REVERSE)
        area=layout['image']
        desired=(current,area) if current and area else None
        old_image=previous[0] if previous and (not desired or previous[0] is not current) else None
        screen.refresh()
        if desired:
            # Refresh the image placement after curses paints the UI. The PNG
            # stays uploaded; a new placement ID forces multiplexer replay.
            try:
                options=dict(zoom=state.zoom,pan_x=state.pan_x,pan_y=state.pan_y)
                if force_upload: options['force_upload']=True
                current.draw(*area,**options)
                force_upload=False
            except ValueError as exc:
                state.zoom,state.pan_x,state.pan_y=1.0,.5,.5
                state.status='Zoom unavailable: '+str(exc)
                put(h-2,0,state.status,attr=curses.A_DIM)
                put(body_top-1,0,variant+' | Zoom 1.0x | '+doc['captured_at'][:19])
                screen.refresh()
                current.draw(*area)
        # On comparison, place the next image before hiding the old one.
        if old_image: old_image.hide()
        previous=desired
        animating=animating_view and state.playing
        screen.timeout(180 if startup_replay and desired else state.delay if animating else -1)
        key=screen.getch()
        if key==-1 and startup_replay and desired:
            # Replay once with a fresh image ID. For animations, the same timer
            # tick also advances the capture; still images then block for input.
            current.draw(*area,zoom=state.zoom,pan_x=state.pan_x,pan_y=state.pan_y,force_upload=True)
            startup_replay=False
            if animating:
                state.frame=(state.frame+1)%len(frames)
                continue
            screen.timeout(-1)
            key=screen.getch()
        elif key==-1 and animating:
            state.frame=(state.frame+1)%len(frames)
            continue
        if key==-1: continue
        if key==curses.KEY_RESIZE: force_upload=True
        else: startup_replay=False
        state.status=''
        if frames and not state.original:
            if key==ord(' '):
                state.playing=not state.playing
                state.status='Playing.' if state.playing else 'Paused. Use left/right to step.'
                continue
            if key in (curses.KEY_LEFT,ord(',')):
                state.playing=False;state.frame=(state.frame-1)%len(frames)
                state.status=f'Paused on frame {state.frame+1}/{len(frames)}.';continue
            if key in (curses.KEY_RIGHT,ord('.')):
                state.playing=False;state.frame=(state.frame+1)%len(frames)
                state.status=f'Paused on frame {state.frame+1}/{len(frames)}.';continue
            if key==ord('['):
                state.delay=min(3000,int(state.delay*1.5)+1)
                state.status=f'Slower: {state.delay} ms per frame.';continue
            if key==ord(']'):
                state.delay=max(80,int(state.delay/1.5))
                state.status=f'Faster: {state.delay} ms per frame.';continue
        if key in (ord('q'),ord('Q'),27): return
        action=None;dy=0;dx=0
        if key==curses.KEY_MOUSE:
            try:
                _,mx,my,_,buttons=curses.getmouse()
                if buttons & (curses.BUTTON1_CLICKED|curses.BUTTON1_PRESSED):
                    if collection:
                        try:
                            if collection.click(mx,my):continue
                        except (ValueError,OSError) as exc:
                            state.status='Evidence unavailable: '+str(exc);continue
                    match=next((hit for hit in hits+panel_tabs if hit['row']==my and hit['col']<=mx<hit['col']+hit['width']),None)
                    if match: action=match['action']
                    elif panel and panel[0]<=my<panel[0]+panel[2] and panel[1]<=mx<panel[1]+panel[3]: state.focus='details'
                    else:
                        state.focus='image';state.status='Saved screenshot. Use + to zoom; it is not a live website.'
                else:
                    if panel and panel[0]<=my<panel[0]+panel[2] and panel[1]<=mx<panel[1]+panel[3]: state.focus='details'
                    else: state.focus='image'
                    if buttons & getattr(curses,'BUTTON4_PRESSED',0): dy=-3
                    elif buttons & getattr(curses,'BUTTON5_PRESSED',0): dy=3
            except curses.error: pass
        elif key in (curses.KEY_UP,ord('k')):dy=-1
        elif key in (curses.KEY_DOWN,ord('j')):dy=1
        elif key==curses.KEY_LEFT:dx=-1
        elif key==curses.KEY_RIGHT:dx=1
        elif key==curses.KEY_NPAGE:
            if pdf_available(doc) and state.focus=='image':action='}'
            else:dy=8
        elif key==curses.KEY_PPAGE:
            if pdf_available(doc) and state.focus=='image':action='{'
            else:dy=-8
        elif key==9:action='tab'
        elif key in (curses.KEY_HOME,):action='v'
        elif 0<=key<256:
            action=chr(key).lower()
            if action=='=':action='+'
        if action:
            try:
                if action=='x' and pdf_available(doc):
                    skim.open(collection.doc if collection else doc,collection.active if collection else state.index)
                    state.status='Opened the full PDF with evidence highlights in Skim.'
                    continue
                handled=navigator.action(action,doc,state,bool(graphics))
                if not handled:handled=collection.action(action) if collection else False
                if not handled:
                    apply_action(state,action,doc,'original' in graphics)
                    if collection and action in ('v','i','e'):
                        state.details=True
            except (ValueError,OSError) as exc: state.status='Evidence unavailable: '+str(exc)
        if dy or dx:
            if state.focus=='details' and panel:state.scroll=max(0,state.scroll+dy)
            elif state.zoom>1:
                state.pan_y=max(0,min(1,state.pan_y+(.1 if dy>0 else -.1 if dy<0 else 0)))
                state.pan_x=max(0,min(1,state.pan_x+(.1 if dx>0 else -.1 if dx<0 else 0)))
            else:state.status='The whole image is fitted. Zoom + before panning.'

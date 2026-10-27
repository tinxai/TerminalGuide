"""One terminal evidence pane for a repository explanation spanning many files."""
from dataclasses import dataclass
import os
import re
import sys
import textwrap

from terminal_ui import run_terminal
from workspace_model import resolve_step, source_link, tree_rows
from annotation_card import draw_annotation_card, card_height, CHROME_ROWS
from code_style import evidence_slot, init_code_palette
from code_diagram import diagram, hit_node, move_node


CTRL_ENTER = 0x110001


@dataclass
class FileView:
    annotation: int = 0
    top: int = 0
    left: int = 0
    query: str = ''
    note_top: int = 0


class WorkspaceState:
    def __init__(self, doc, index, highlight=False):
        self.doc = doc
        self.files = [FileView(top=max(0, f['annotations'][0]['start_line']-3) if f['annotations'] else 0)
                      for f in doc['files']]
        self.active = 0
        self.mode = 'code'
        self.focus = 'code'
        self.tree_visible = True
        self.tree_overlay = False
        self.tree_cursor = 0
        self.tree_top = 0
        self.flow_index = 0
        self.flow_anchors = {}
        for step in range(len(doc['flow'])):
            self.flow_anchors.setdefault(resolve_step(doc,step),step)
        self.flow_top = 0
        self.flow_outline = False
        self.flow_manual = False
        self.flow_compact = len(doc['flow']) > 8
        self.flow_trace = False
        self.flow_all_edges = False
        self.status = ''
        self.highlight = highlight
        self.marks = ['unread'] * len(doc['annotations'])
        self.copied = None
        self.open_v2 = False
        self.select_global(index)

    @property
    def file(self):
        return self.doc['files'][self.active]

    @property
    def view(self):
        return self.files[self.active]

    def global_index(self):
        return next((i for i,a in enumerate(self.doc['annotations'])
                     if a['file_index'] == self.active and a['local_index'] == self.view.annotation), None)

    def select_file(self, index):
        self.active = index % len(self.files)
        self.tree_cursor = next(i for i,row in enumerate(tree_rows(self.doc)) if row['file_index'] == self.active)
        self.tree_overlay = False
        self.mode, self.focus = 'code', 'code'
        self.flow_index = self.flow_anchors.get((self.active,self.view.annotation),self.flow_index)

    def select_global(self, index, highlight=None):
        if highlight is not None:
            self.highlight = highlight
        note = self.doc['annotations'][index % len(self.doc['annotations'])]
        self.select_file(note['file_index'])
        self.view.annotation = note['local_index']
        self.view.top, self.view.left, self.view.note_top = max(0,note['start_line']-3), 0, 0
        self.flow_index = self.flow_anchors.get((self.active,self.view.annotation),self.flow_index)

    def next_annotation(self, delta):
        index = self.global_index()
        self.select_global((index if index is not None else (-1 if delta>0 else 0))+delta)

    def jump_step(self, index, highlight=None):
        if highlight is not None:
            self.highlight = highlight
        fi, ai = resolve_step(self.doc,index)
        self.select_file(fi)
        self.view.annotation = ai
        self.view.top, self.view.left, self.view.note_top = max(0,self.file['annotations'][ai]['start_line']-3), 0, 0
        self.flow_index = index


def layout(height, width, state):
    top, rows = 5, max(1,height-7)
    # Diagram mode is a dashboard: use the full pane instead of squeezing the
    # architecture beside a source-file tree.
    if state.mode == 'flow':
        return dict(tree=None, content=(top,0,rows,width-1))
    if width < 100 and state.tree_overlay:
        return dict(tree=(top,0,rows,width-1), content=None)
    tree_width = min(30,max(22,width//5)) if width>=100 and state.tree_visible else 0
    return dict(tree=(top,0,rows,tree_width) if tree_width else None,
                content=(top,tree_width+2 if tree_width else 0,rows,width-tree_width-3 if tree_width else width-1))


def file_tabs(doc, active, width):
    """Keep the active tab visible even when there are many long file names."""
    names = [f['title'] for f in doc['files']]
    names = [f['path'] if names.count(f['title'])>1 else f['title'] for f in doc['files']]
    labels = [f'[{i+1} {name}]' for i,name in enumerate(names)]
    # Show preceding tabs when they fit, but never lose the selected tab.
    start = 0
    budget = sum(len(label)+1 for label in labels[:active+1])-1
    while start<active and budget>width:
        budget -= len(labels[start])+1
        start += 1
    tabs, col = [], 0
    for i in range(start,len(names)):
        label = labels[i]
        if col and col+len(label)>width:
            if i<=active:
                tabs, col = [], 0
            else:
                break
        label = label[:max(1,width-col)]
        tabs.append(dict(file=i,col=col,label=label,width=len(label)))
        col += len(label)+1
        if col>=width: break
    return tabs


def flow_rows(doc):
    rows = []
    indices = {step['id']: i for i,step in enumerate(doc['flow'])}
    citations = {(a['file'],a['id']): i+1 for i,a in enumerate(doc['annotations'])}
    citation_by_step = [citations[(step['file'],step['annotation'])] for step in doc['flow']]
    for index,step in enumerate(doc['flow']):
        fi,ai = resolve_step(doc,index)
        note = doc['files'][fi]['annotations'][ai]
        rows.append((f"[{citation_by_step[index]}] {step['label']}",index,'node'))
        rows.append((f"    {step['file']}:L{note['start_line']}-{note['end_line']}",index,'source'))
        for edge in doc['edges']:
            if edge['from'] == step['id']:
                target = indices[edge['to']]
                rows.append((f"    +-- {edge['label']} --> [{citation_by_step[target]}] {doc['flow'][target]['label']}",target,'edge'))
        rows.append(('',None,'gap'))
    return rows


def annotation_cards(file, active, top, body_top, rows, width):
    """Fit complete visible cards around the active one without overlap."""
    candidates = [active]+[i for i,a in enumerate(file['annotations'])
                           if i!=active and a['end_line']>=top+1 and a['start_line']<=top+rows]
    cards,used = [],0
    for i in candidates:
        note = file['annotations'][i]
        lines = textwrap.wrap(note['note'].replace('\n',' '),max(4,width-6)) or ['']
        if i==active and card_height(lines)>rows:
            # Keep the box and COPY button inside the canvas; the complete
            # note remains available through V instead of silently clipping.
            count = max(1,rows-CHROME_ROWS)
            lines = lines[:max(0,count-1)]+['… V full note']
        height = card_height(lines)
        extra = height+(1 if cards else 0)
        if used+extra<=rows:
            cards.append(dict(annotation=i,lines=lines,height=height))
            used += extra
    cards.sort(key=lambda c:file['annotations'][c['annotation']]['start_line'])
    next_y = body_top
    for position,card in enumerate(cards):
        note = file['annotations'][card['annotation']]
        remaining = sum(c['height']+1 for c in cards[position+1:])
        latest = body_top+rows-card['height']-remaining
        target = body_top+note['start_line']-1-top
        card['y'] = min(max(next_y,target-1),latest)
        next_y = card['y']+card['height']+1
    return cards


class WorkspaceInput:
    """Normalize ncurses/SGR clicks and ignore complete or fragmented pastes."""
    def __init__(self,screen):
        self.screen = screen
        self.pasting, self.tail = False, ''
        self.enabled = False
        try:
            os.write(sys.stdout.fileno(),b'\x1b[?1000h\x1b[?1006h\x1b[?2004h')
            self.enabled = True
        except OSError:
            pass

    def close(self):
        if self.enabled:
            try: os.write(sys.stdout.fileno(),b'\x1b[?1000l\x1b[?1006l\x1b[?2004l')
            except OSError: pass

    def drain(self,first=None):
        self.screen.nodelay(True)
        try:
            for _ in range(100000):
                code = self.screen.getch() if first is None else first
                first = None
                if code==-1: break
                if 0<=code<256: self.tail = (self.tail+chr(code))[-6:]
                if self.tail=='\x1b[201~':
                    self.pasting,self.tail = False,''
                    break
        finally:
            self.screen.nodelay(False)

    def read(self):
        import curses
        from herdr_integration import mouse_wheel_delta
        key = self.screen.getch()
        if self.pasting:
            self.drain(key)
            return 'ignore',None
        if key==curses.KEY_MOUSE:
            try:
                _,x,y,_,buttons = curses.getmouse()
                if buttons & (curses.BUTTON1_PRESSED|curses.BUTTON1_CLICKED): return 'click',(x,y)
                return 'scroll',mouse_wheel_delta(buttons,curses)
            except curses.error:
                return 'ignore',None
        if key!=27: return 'key',key
        sequence = ''
        self.screen.timeout(50)
        try:
            for _ in range(64):
                code = self.screen.getch()
                if code==-1: break
                if 0<=code<256: sequence += chr(code)
                if sequence=='[200~':
                    self.pasting = True
                    self.drain()
                    return 'ignore',None
                if sequence.endswith(('M','m','u','~')): break
        finally:
            self.screen.timeout(-1)
        if not sequence: return 'key',27
        # Kitty CSI-u and xterm modifyOtherKeys encodings for Ctrl+Enter.
        if sequence in ('[13;5u', '[27;5;13~'):
            return 'key',CTRL_ENTER
        match = re.fullmatch(r'\[<(\d+);(\d+);(\d+)([Mm])',sequence)
        if not match: return 'ignore',None
        button,x,y = (int(match.group(i)) for i in (1,2,3))
        if button&64: return 'scroll',3 if button&1 else -3
        if button&3==0 and not button&32 and match.group(4)=='M': return 'click',(x-1,y-1)
        return 'ignore',None


HELP = [
    'Files are saved together in one immutable evidence snapshot.',
    'Click a file tab or use [ / ] to switch files. Each file keeps its scroll and search.',
    'T focuses or hides the file tree; Up/Down selects entries and Enter opens a file.',
    'Highlighted files have source annotations. Context files are dimmed.',
    'Tab / Shift+Tab (N/P) follows annotations across all files.',
    'Rounded cards point to cited lines; click a card to select it or COPY for its explanation and source.',
    'Click a card to highlight it in the source; 0 clears the highlight without moving the selection.',
    'G opens the staged diagram when authored; otherwise it toggles the classic component diagram.',
    'Directional arrows select the nearest card; Enter or a click opens its exact code.',
    'Click a node card to open its source, or an outgoing link to open its target. G returns to the diagram.',
    '+ expands diagram cards; - fits a compact overview. F traces one component; A toggles every authored connector.',
    'L switches diagram / text outline. Wheel and Page Up/Down scroll large diagrams.',
    'Diagram arrows are assistant-authored explanations, not a recorded runtime trace.',
    'V toggles the complete annotation and exact quote; E returns to its source.',
    'Arrows / Page Up / Page Down scroll. / searches the active file; F3 finds the next match.',
    'R marks reviewed; F flags; Y copies the current annotation and source.',
    'Q / Escape closes. This workspace does not edit source files.',
]


def view_workspace(doc,index):
    # Start in the normal source workspace. G (or Ctrl+Enter) promotes an
    # authored diagram to the richer staged viewer; unsupported terminals fall
    # back to the classic in-pane diagram instead of losing the workflow.
    state = WorkspaceState(doc,index)
    run_terminal(lambda screen: run_workspace(screen,doc,state))
    if not state.open_v2:
        return
    selected = state.global_index()
    try:
        from diagram_viewer_v2 import view_diagram
        if view_diagram(doc,index if selected is None else selected,force=True):
            return
    except Exception:
        pass
    state.open_v2 = False
    state.mode = 'flow'
    run_terminal(lambda screen: run_workspace(screen,doc,state))


def run_workspace(screen,doc,state):
    import curses
    from herdr_integration import syntax_segments,annotation_copy_text,copy_to_clipboard
    try: curses.curs_set(0)
    except curses.error: pass
    screen.keypad(True)
    try:
        curses.mousemask(curses.ALL_MOUSE_EVENTS)
        curses.mouseinterval(0)
    except curses.error: pass
    colors,_,syntax,tint = init_code_palette(curses)
    reader = WorkspaceInput(screen)
    tree = tree_rows(doc)
    graph = flow_rows(doc)
    graph_cache = {}
    citation_numbers = {(a['file'],a['local_index']): i+1 for i,a in enumerate(doc['annotations'])}
    step_numbers = [citation_numbers[(doc['files'][fi]['path'], ai)]
                    for fi, ai in (resolve_step(doc, i) for i in range(len(doc['flow'])))]
    def put(y,x,value,width=None,attr=0):
        h,w = screen.getmaxyx()
        limit = min(w-x-1,width if width is not None else w)
        if 0<=y<h and 0<=x<w-1 and limit>0:
            try: screen.addnstr(y,x,value,limit,attr)
            except curses.error: pass
    def wrapped(paragraphs,width):
        return [line for paragraph in paragraphs for line in (textwrap.wrap(paragraph,max(1,width)) or [''])]
    def note_lines(file,annotation,width):
        if not file['annotations']: return ['Context file: no annotations.']
        a = file['annotations'][annotation]
        number = citation_numbers[(file['path'],annotation)]
        location = [f"{file['path']}:L{a['start_line']}-{a['end_line']}"]
        if file.get('source_url'):
            location.append('GitHub: '+source_link(doc,file,a['start_line'],a['end_line']))
        return wrapped([f"[{number}] {a['label']}",*location,'',a['note'],'','Exact quote:',a['quote'],'','SHA256: '+file['sha256'][:12]],width)
    def copy_annotation(index):
        note = doc['annotations'][index]
        file = doc['files'][note['file_index']]
        try:
            copy_to_clipboard(annotation_copy_text(dict(file,captured_at=doc['captured_at']),
                                                   note['local_index'],number=index+1))
            state.copied = index
            state.status = 'Copied annotation and exact source.'
        except OSError as exc:
            state.status = str(exc)
    def search_prompt():
        value = ''
        while True:
            h,w = screen.getmaxyx()
            screen.move(h-2,0);screen.clrtoeol()
            put(h-2,0,'Find in '+state.file['path']+': '+value)
            screen.refresh()
            char = screen.get_wch()
            if char in ('\n','\r',curses.KEY_ENTER): return value
            if char=='\x1b': return None
            if char in (curses.KEY_BACKSPACE,'\x7f','\b'): value = value[:-1]
            elif isinstance(char,str) and char.isprintable() and len(value)<200: value += char
    try:
        while True:
            screen.erase()
            h,w = screen.getmaxyx()
            if h<14 or w<50:
                put(0,0,'Resize to 50x14 for code workspace; Q closes.')
                screen.refresh()
                kind,key = reader.read()
                if kind=='key' and key in (ord('q'),27): return
                continue
            file,view = state.file,state.view
            current = file['annotations'][view.annotation] if file['annotations'] else None
            global_index = state.global_index()
            put(0,0,'PAGEGUIDE / CODE WORKSPACE  '+doc['title'],attr=curses.A_BOLD)
            location = f"L{current['start_line']}-{current['end_line']}" if current else 'context file'
            put(1,0,f"{file['path']}  {location} | Saved {doc['captured_at'][:19]} UTC",attr=curses.A_DIM)
            controls = [('g','Diagram'),('t','Files'),('v','Note'),('?','Help')]
            if state.mode=='flow':
                controls.insert(1,('l','Diagram' if state.flow_outline else 'Outline'))
                controls.insert(2,(('+' if state.flow_compact else '-'),
                                   ('Expand' if state.flow_compact else 'Compact')))
                controls.insert(3,('f','Trace'))
                controls.insert(4,('a','Primary' if state.flow_all_edges else 'All Edges'))
            buttons,col = [],0
            for action,label in controls:
                caption=f'[{action.upper()} {label}]'
                put(2,col,caption,attr=curses.A_REVERSE)
                buttons.append((col,len(caption),action));col += len(caption)+1
            put(2,col,f"{state.marks.count('reviewed')}/{len(state.marks)} reviewed",attr=curses.A_DIM)
            tabs = file_tabs(doc,state.active,w-1)
            for tab in tabs:
                put(3,tab['col'],tab['label'],attr=curses.A_REVERSE if tab['file']==state.active else curses.A_DIM)
            hint = '* annotated file | [ / ] files | Tab next evidence'
            if any(f.get('source_url') for f in doc['files']):
                hint += ' | source links open GitHub'
            put(4,0,hint,attr=curses.A_DIM)
            boxes = layout(h,w,state)
            tree_box,content = boxes['tree'],boxes['content']
            if tree_box:
                y,x,rows,cols = tree_box
                # Keep the tree cursor visible when files have deep paths.
                state.tree_top = max(0,min(state.tree_top,max(0,len(tree)-rows)))
                if state.tree_cursor<state.tree_top: state.tree_top = state.tree_cursor
                if state.tree_cursor>=state.tree_top+rows: state.tree_top = state.tree_cursor-rows+1
                for row,entry in enumerate(tree[state.tree_top:state.tree_top+rows],y):
                    fi = entry['file_index']
                    annotated = fi is not None and bool(doc['files'][fi]['annotations'])
                    attr = colors.get(fi%6+1,0) if annotated else curses.A_DIM
                    if fi==state.active: attr |= curses.A_BOLD
                    if state.focus=='tree' and row-y+state.tree_top==state.tree_cursor: attr |= curses.A_REVERSE
                    prefix = '> ' if fi==state.active else '* ' if annotated else '  '
                    put(row,x,prefix+entry['label'],cols,attr)
                if content:
                    for row in range(y,h-2): put(row,cols,'|',1,curses.A_DIM)
            graph_hits = {}
            canvas = None
            card_hits = []
            code_rows = content[2] if content else tree_box[2]
            if content:
                y,x,rows,cols = content
                if state.mode=='flow':
                    put(y,x,'AUTHORED FLOW / '+('OUTLINE' if state.flow_outline else 'DIAGRAM'),cols,curses.A_BOLD)
                    put(y+1,x,'Arrows move | Enter source | +/- zoom | F trace | A all edges',cols,curses.A_DIM)
                    if not graph:
                        put(y+2,x,'No flow steps were included in this snapshot.',cols)
                    elif state.flow_outline:
                        starts = [i for i,(_,node,kind) in enumerate(graph) if node==state.flow_index and kind=='node']
                        start = starts[0]
                        if not state.flow_manual and (start<state.flow_top or start>=state.flow_top+rows-2): state.flow_top = start
                        state.flow_top = max(0,min(state.flow_top,max(0,len(graph)-(rows-2))))
                        for row,(line,node,kind) in enumerate(graph[state.flow_top:state.flow_top+rows-2],y+2):
                            attr = colors.get(evidence_slot(step_numbers[node or 0])+1,0)
                            if node==state.flow_index and kind=='node': attr |= curses.A_REVERSE
                            put(row,x,line,cols,attr)
                            if node is not None: graph_hits[row] = node
                    else:
                        trace_index = state.flow_index if state.flow_trace else None
                        graph_key = (cols,state.flow_compact,trace_index,state.flow_all_edges)
                        if graph_key not in graph_cache:
                            graph_cache[graph_key] = diagram(doc,cols,compact=state.flow_compact,
                                                             sidebar=state.flow_compact,
                                                             trace=trace_index,
                                                             all_edges=state.flow_all_edges)
                        canvas = graph_cache[graph_key]
                        selected = canvas['nodes'][state.flow_index]
                        visible = rows-2
                        if not state.flow_manual:
                            if selected['y']<state.flow_top: state.flow_top = selected['y']
                            elif selected['y']+selected['height']>state.flow_top+visible:
                                state.flow_top = selected['y'] if selected['height']>=visible else selected['y']+selected['height']-visible
                        state.flow_top = max(0,min(state.flow_top,max(0,len(canvas['rows'])-visible)))
                        for row,line in enumerate(canvas['rows'][state.flow_top:state.flow_top+visible],y+2):
                            put(row,x,line,cols,curses.A_DIM)
                        traced = {state.flow_index}
                        if state.flow_trace:
                            ids = {step['id']: i for i,step in enumerate(doc['flow'])}
                            selected_id = doc['flow'][state.flow_index]['id']
                            for edge in doc['edges']:
                                if edge['from']==selected_id or edge['to']==selected_id:
                                    traced.update((ids[edge['from']],ids[edge['to']]))
                        for node in canvas['nodes']:
                            color = colors.get(evidence_slot(node['number'])+1,0)
                            for offset in range(node['height']):
                                row = node['y']+offset-state.flow_top
                                if 0<=row<visible:
                                    attr = (color|curses.A_BOLD) if not state.flow_trace or node['index'] in traced else curses.A_DIM
                                    if node['index']==state.flow_index and offset<=1: attr |= curses.A_REVERSE
                                    line = canvas['rows'][node['y']+offset][node['x']:node['x']+node['width']]
                                    put(y+2+row,x+node['x'],line,node['width'],attr)
                        for mark in canvas.get('sidebar_marks',[]):
                            row = mark['row']-state.flow_top
                            if 0<=row<visible:
                                attr = colors.get(evidence_slot(canvas['nodes'][mark['index']]['number'])+1,0)|curses.A_BOLD
                                if mark['index']==state.flow_index: attr |= curses.A_REVERSE
                                put(y+2+row,x+mark['x'],mark['symbol'],len(mark['symbol']),attr)
                elif state.mode in ('note','help'):
                    lines = wrapped(HELP,cols) if state.mode=='help' else note_lines(file,view.annotation,cols)
                    view.note_top = max(0,min(view.note_top,max(0,len(lines)-rows)))
                    for row,line in enumerate(lines[view.note_top:view.note_top+rows],y): put(row,x,line,cols)
                else:
                    note_width = min(42,max(30,cols//3)) if cols>=85 and current else 0
                    source_width = cols-note_width-7 if note_width else cols
                    code_rows = rows
                    view.top = max(0,min(view.top,len(file['lines'])-1))
                    for row,number in enumerate(range(view.top,min(len(file['lines']),view.top+rows)),y):
                        owners = [i for i,a in enumerate(file['annotations']) if a['start_line']<=number+1<=a['end_line']]
                        owner = view.annotation if view.annotation in owners else owners[0] if owners else None
                        number_id = citation_numbers[(file['path'],owner)] if owner is not None else None
                        marker = str(number_id) if owner is not None else ' '
                        prefix = f'{marker:>2} {number+1:>5} | '
                        annotation_color = colors.get(evidence_slot(number_id)+1,0) if number_id else curses.A_DIM
                        prefix_attr = annotation_color|curses.A_BOLD if owner is not None else curses.A_DIM
                        if state.highlight and owner == view.annotation:
                            prefix_attr |= curses.A_REVERSE
                        put(row,x,prefix,source_width,prefix_attr)
                        if owner is not None:
                            item = file['annotations'][owner]
                            edge = '╭' if number+1==item['start_line'] else '╰' if number+1==item['end_line'] else '│'
                            put(row,x+len(prefix)-2,edge,1,annotation_color)
                        source = file['lines'][number].expandtabs(4)[view.left:]
                        col = x+len(prefix)
                        region = evidence_slot(number_id) if number_id else None
                        tinted = region is not None and (region,'default') in tint
                        if tinted:
                            # Fill through the source edge, including blank cited
                            # lines; keep the gutter, arrows and cards separate.
                            put(row,col,' '*max(0,source_width-len(prefix)),
                                max(0,source_width-len(prefix)),tint[(region,'default')])
                        for token,kind in syntax_segments(source):
                            attr = tint.get((region,kind),syntax.get(kind,0)) if tinted else syntax.get(kind,0)
                            put(row,col,token,x+source_width-col,attr);col += len(token)
                            if col>=x+source_width: break
                        if view.query:
                            match = source.lower().find(view.query.lower())
                            if match>=0: put(row,x+len(prefix)+match,source[match:match+len(view.query)],source_width-len(prefix)-match,curses.A_REVERSE)
                    if note_width:
                        nx = x+source_width+7
                        put(y-1,nx,' ANNOTATIONS '.center(note_width),note_width,curses.A_BOLD|curses.A_REVERSE)
                        cards = annotation_cards(file,view.annotation,view.top,y,rows,note_width)
                        for position,card in enumerate(cards):
                            ai = card['annotation']
                            note = file['annotations'][ai]
                            number = citation_numbers[(file['path'],ai)]
                            color = colors.get(evidence_slot(number)+1,0)|curses.A_BOLD
                            card_color = color | (curses.A_REVERSE
                                                  if state.highlight and ai==view.annotation else 0)
                            if note['end_line']>=view.top+1 and note['start_line']<=view.top+rows:
                                target = y+max(note['start_line']-1,view.top)-view.top
                                source_edge,lane,anchor = nx-7,nx-2-position%4,card['y']+1
                                put(target,source_edge,'◀'+'─'*(lane-source_edge),lane-source_edge+1,color)
                                if anchor!=target:
                                    down = anchor>target
                                    put(target,lane,'┐' if down else '┘',1,color)
                                    for row in range(min(target,anchor)+1,max(target,anchor)):
                                        put(row,lane,'│',1,color)
                                    put(anchor,lane,('└' if down else '┌')+'─'*(nx-lane-1),nx-lane,color)
                                else:
                                    put(anchor,lane,'─'*(nx-lane),nx-lane,color)
                            hit = draw_annotation_card(put,card['y'],nx,note_width,number,
                                                       note['label'],card['lines'],card_color,
                                                       body_attr=curses.A_BOLD,button_attr=curses.A_REVERSE,
                                                       copied=state.copied==number-1)
                            card_hits.append(dict(hit,index=number-1))
            if state.status:
                status_text = state.status
            elif state.mode=='flow':
                status_text = 'Flow arrows are authored explanations; source quotes are checked.'
            elif state.highlight and current is not None:
                number = citation_numbers[(file['path'],view.annotation)]
                status_text = (f'HIGHLIGHT ACTIVE · [{number}] {current["label"]} · '
                               'press 0 to clear highlight')
            else:
                status_text = 'Click tabs / tree / flow steps to navigate the same saved workspace.'
            put(h-2,0,status_text,attr=curses.A_DIM)
            reset_hint = '0 clear highlight | ' if state.highlight else ''
            footer = (reset_hint + 'Q close | Ctrl+Enter visual | arrows navigate | Enter source | +/- zoom | F trace'
                      if state.mode=='flow' else
                      reset_hint + 'Q close | G staged diagram | Ctrl+Enter alternate | T tree | V note | [/] files')
            put(h-1,0,footer,attr=curses.A_REVERSE)
            screen.refresh()
            kind,value = reader.read()
            state.status = ''
            delta = 0
            if kind=='ignore': continue
            if kind=='click':
                mx,my = value
                if my==2:
                    value = next((ord(action) for col,width,action in buttons if col<=mx<col+width),-1)
                    kind = 'key'
                elif my==3:
                    hit = next((tab for tab in tabs if tab['col']<=mx<tab['col']+tab['width']),None)
                    if hit: state.select_file(hit['file'])
                    continue
                elif tree_box and tree_box[0]<=my<tree_box[0]+tree_box[2] and mx<tree_box[3]:
                    index = my-tree_box[0]+state.tree_top
                    if index<len(tree):
                        state.tree_cursor = index
                        if tree[index]['file_index'] is not None: state.select_file(tree[index]['file_index'])
                    continue
                elif content and state.mode=='flow':
                    cy,cx,cr,cc = content
                    target = None
                    if cx<=mx<cx+cc and cy+2<=my<cy+cr:
                        target = hit_node(canvas,mx-cx,my-cy-2+state.flow_top) if canvas else graph_hits.get(my)
                    if target is not None: state.jump_step(target, highlight=True)
                    continue
                else:
                    hit = next((card for card in card_hits if card['x']<=mx<card['x']+card['width']
                                and card['y']<=my<card['y']+card['height']),None)
                    if hit:
                        state.select_global(hit['index'], highlight=True)
                        if my==hit['copy_row']: copy_annotation(hit['index'])
                        continue
                    state.focus = 'code'
                    continue
            if kind=='scroll': delta = value
            elif kind=='key':
                key = value
                if key in (ord('q'),ord('Q'),27): return
                if key == ord('0') and state.highlight:
                    state.highlight = False
                    state.status = 'Highlight cleared.'
                if key == CTRL_ENTER:
                    if doc['flow']:
                        state.open_v2 = True
                        return
                    state.status = 'No authored diagram is available for this workspace.'
                if key in (9,ord('n')): state.next_annotation(1)
                elif key in (getattr(curses,'KEY_BTAB',-999),ord('p')): state.next_annotation(-1)
                elif key in (ord('['),ord(']')): state.select_file(state.active+(1 if key==ord(']') else -1))
                elif key in (ord('g'),ord('G')):
                    if doc.get('view') == 'diagram' and state.mode != 'flow':
                        state.open_v2 = True
                        return
                    state.mode = 'code' if state.mode=='flow' else 'flow';state.focus = 'code';state.tree_overlay = False
                    state.flow_manual = False
                elif key in (ord('l'),ord('L')) and state.mode=='flow':
                    state.flow_outline = not state.flow_outline;state.flow_top = 0;state.flow_manual = False
                elif key in (ord('+'),ord('=')) and state.mode=='flow':
                    state.flow_compact = False;state.flow_top = 0;state.flow_manual = False
                    state.status = 'Expanded component cards; relationship labels are clickable.'
                elif key in (ord('-'),ord('_')) and state.mode=='flow':
                    state.flow_compact = True;state.flow_top = 0;state.flow_manual = False
                    state.status = 'Compact architecture overview.'
                elif key in (ord('f'),ord('F')) and state.mode=='flow':
                    state.flow_trace = not state.flow_trace
                    state.status = 'Tracing direct component connections.' if state.flow_trace else 'Flow trace cleared.'
                elif key in (ord('a'),ord('A')) and state.mode=='flow':
                    state.flow_all_edges = not state.flow_all_edges
                    state.status = 'Showing every authored connector.' if state.flow_all_edges else 'Showing clean primary-flow connectors.'
                elif key in (ord('t'),ord('T')):
                    if state.mode=='flow':
                        state.mode='code';state.tree_visible=True;state.focus='tree'
                    elif w<100:
                        state.tree_overlay = not state.tree_overlay
                        state.focus = 'tree' if state.tree_overlay else 'code'
                    else:
                        if not state.tree_visible: state.tree_visible = True;state.focus = 'tree'
                        elif state.focus!='tree': state.focus = 'tree'
                        else: state.tree_visible = False;state.focus = 'code'
                elif key in (ord('v'),ord('V')):
                    if state.mode=='flow' and doc['flow']: state.jump_step(state.flow_index)
                    state.mode = 'code' if state.mode=='note' else 'note';state.view.note_top = 0;state.focus = 'code';state.tree_overlay = False
                elif key==ord('?'): state.mode = 'help';view.note_top = 0;state.focus = 'code';state.tree_overlay = False
                elif key in (ord('e'),curses.KEY_HOME):
                    state.mode = 'code';view.top = max(0,current['start_line']-3) if current else 0;view.left = 0
                elif key in (curses.KEY_DOWN,ord('j')): delta = 1
                elif key in (curses.KEY_UP,ord('k')): delta = -1
                elif key in (curses.KEY_NPAGE,ord(' '),curses.KEY_PPAGE):
                    delta = max(1,code_rows-(3 if state.mode=='flow' else 1))*(-1 if key==curses.KEY_PPAGE else 1)
                    if state.mode=='flow':
                        state.flow_top = max(0,state.flow_top+delta);state.flow_manual = True;delta = 0
                elif key in (10,13,curses.KEY_ENTER,curses.KEY_RIGHT) and state.focus=='tree':
                    if tree[state.tree_cursor]['file_index'] is not None: state.select_file(tree[state.tree_cursor]['file_index'])
                elif key in (10,13,curses.KEY_ENTER) and state.mode=='flow' and doc['flow']: state.jump_step(state.flow_index)
                elif state.mode=='flow' and key in (curses.KEY_RIGHT,curses.KEY_LEFT) and doc['flow']:
                    if not state.flow_outline and canvas:
                        state.flow_index = move_node(canvas,state.flow_index,
                                                     'right' if key==curses.KEY_RIGHT else 'left')
                    else:
                        state.flow_index = (state.flow_index+(1 if key==curses.KEY_RIGHT else -1))%len(doc['flow'])
                    state.flow_manual = False
                elif key==curses.KEY_RIGHT: view.left += 8
                elif key==curses.KEY_LEFT: view.left = max(0,view.left-8)
                elif key in (ord('r'),ord('f')) and global_index is not None:
                    mark = 'reviewed' if key==ord('r') else 'flagged'
                    state.marks[global_index] = 'unread' if state.marks[global_index]==mark else mark
                elif key==ord('y') and current:
                    copy_annotation(global_index)
                elif key==ord('/'):
                    query = search_prompt()
                    if query is not None:
                        view.query = query
                        hits = [i for i,line in enumerate(file['lines']) if query and query.lower() in line.lower()]
                        if hits: view.top = hits[0];view.left = 0
                        state.status = f'{len(hits)} matching lines in {file["path"]}'
                        state.mode = 'code'
                elif key==getattr(curses,'KEY_F3',-999) and view.query:
                    hits = [i for i,line in enumerate(file['lines']) if view.query.lower() in line.lower()]
                    if hits: view.top = next((i for i in hits if i>view.top),hits[0])
            if delta:
                if state.focus=='tree': state.tree_cursor = max(0,min(len(tree)-1,state.tree_cursor+delta))
                elif state.mode=='flow' and doc['flow']:
                    if kind=='scroll': state.flow_top = max(0,state.flow_top+delta);state.flow_manual = True
                    else:
                        if not state.flow_outline and canvas:
                            state.flow_index = move_node(canvas,state.flow_index,'down' if delta>0 else 'up')
                        else:
                            state.flow_index = (state.flow_index+(1 if delta>0 else -1))%len(doc['flow'])
                        state.flow_manual = False
                elif state.mode in ('note','help'): view.note_top = max(0,view.note_top+delta)
                else: view.top = max(0,min(len(file['lines'])-1,view.top+delta))
    finally:
        reader.close()

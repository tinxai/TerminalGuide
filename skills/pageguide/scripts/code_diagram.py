"""Responsive terminal component cards with source-linked relationships.

Cards fill the pane from left to right. Clean connectors are reserved for nearby
forward components; returns, cycles and dense branches use an explicit clickable
link inside the source card instead of drawing long rails across the canvas.
Coordinates are local to the canvas and never stored in the manifest.
"""
import textwrap

from workspace_model import resolve_step


MIN_CARD = 24
MAX_CARD = 38
GUTTER = 5
ROW_GAP = 4
COMPACT_MIN_CARD = 21
COMPACT_MAX_CARD = 34
COMPACT_GUTTER = 12
CIRCLED = '①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳'

KIND_ICON = {
    'process': '◇',
    'service': '⚙',
    'database': '⛁',
    'tool': '◆',
    'input': '▶',
    'output': '■',
}


def icon_badge(kind):
    """Use several terminal cells to make a symbol read as a visual icon."""
    return f'⟦ {KIND_ICON[kind]} ⟧'


def short(text, width):
    return text if len(text) <= width else text[:max(0, width-1)] + '…'


def _card_layout(count, width, compact=False):
    """Return a readable card width and the number of responsive columns."""
    minimum = COMPACT_MIN_CARD if compact else MIN_CARD
    maximum = COMPACT_MAX_CARD if compact else MAX_CARD
    gutter = COMPACT_GUTTER if compact else GUTTER
    target = 23 if compact else 32
    if width < 64 or count < 2:
        return min(46, max(minimum, width-2)), 1, gutter
    columns = min(count, max(1, (width+gutter)//(target+gutter)))
    while columns > 1:
        card_width = (width-(columns-1)*gutter-2)//columns
        if card_width >= minimum:
            return min(maximum, card_width), columns, gutter
        columns -= 1
    return min(46, max(minimum, width-2)), 1, gutter


def _merge(old, new):
    if old == ' ' or old == new:
        return new
    if old in '─│┼' and new in '─│┼':
        return '┼' if old != new else old
    return new


def diagram(doc, width, compact=False, sidebar=False, trace=None, all_edges=False):
    width = max(MIN_CARD, min(width, 240))
    count = len(doc['flow'])
    if not count:
        return dict(rows=[], hits=[], nodes=[], rails=0, columns=0, compact=compact)

    sidebar_width = 35 if sidebar and width >= 135 and count >= 8 else 0
    canvas_width = width-sidebar_width-(2 if sidebar_width else 0)
    region_mode = compact and any(step.get('group') for step in doc['flow'])
    layout_width = canvas_width-(4 if region_mode else 0)
    box_width, columns, gutter = _card_layout(count, layout_width, compact)
    if (compact and count >= 12 and
            layout_width >= 4*COMPACT_MIN_CARD+3*COMPACT_GUTTER+2):
        columns = 4
        box_width = min(COMPACT_MAX_CARD,
                        max(COMPACT_MIN_CARD,(layout_width-(columns-1)*gutter-2)//columns))
    inner = box_width-4
    lane_mode = columns > 1
    indices = {step['id']: i for i, step in enumerate(doc['flow'])}
    numbers = {(a['file'], a['id']): i+1 for i, a in enumerate(doc['annotations'])}
    citation_by_step = [numbers[(step['file'], step['annotation'])] for step in doc['flow']]
    outgoing = [[] for _ in doc['flow']]
    for edge in doc['edges']:
        outgoing[indices[edge['from']]].append((indices[edge['to']], edge['label']))

    # Build cards before positioning them because edge labels contribute to a
    # card's height. Their labels are also reliable click targets when a dense
    # architecture has crossing connector rails.
    nodes, links = [], []
    for index, step in enumerate(doc['flow']):
        fi, ai = resolve_step(doc, index)
        note = doc['files'][fi]['annotations'][ai]
        number = numbers[(step['file'], step['annotation'])]
        title = textwrap.wrap(step['label'], inner) or ['']
        if len(title) > 2:
            title[1] = short(title[1], inner-1)+'…'
        kind = step.get('kind', 'process')
        if compact:
            location = short(f"{step['file']}:L{note['start_line']}-{note['end_line']}", inner)
            body = [f"{icon_badge(kind)} {kind.upper()} [{number}]", *title[:2], location]
            port_offsets = []
            for target,label in outgoing[index]:
                icon = '↻' if target == index else '↩' if target < index else '→'
                port_offsets.append((len(body)+1,target,label))
                body.append(short(f'{icon}{citation_by_step[target]} {label}',inner))
        else:
            body = [f"{icon_badge(kind)}  {kind.upper()}  [{number}]",
                    *title[:2], short(step['file'], inner),
                    f"L{note['start_line']}-{note['end_line']}  • citation [{number}]"]
            port_offsets = []
            for target, label in outgoing[index]:
                port_offsets.append((len(body)+1, target, label))
                icon = '↻' if target == index else '↩' if target < index else '→'
                body.append(short(f'{icon} [{citation_by_step[target]}] {label}', inner))
        nodes.append(dict(index=index, number=number, x=0, y=0,
                          width=box_width, height=len(body)+2, body=body,
                          database=step.get('kind') == 'database',
                          group=step.get('group', ''), relations=outgoing[index],
                          port_offsets=port_offsets))

    # Pack authored components across the pane. Row heights remain independent,
    # so a component with many relationships does not overlap the next row.
    row_heights = []
    for start in range(0, count, columns):
        row_heights.append(max(node['height'] for node in nodes[start:start+columns]))
    # Every multi-column row reserves a relationship lane above its cards.
    # Grouped dashboards reserve one additional row for the region heading.
    row_tops, top = [], (2 if region_mode else 1 if lane_mode else 0)
    for height in row_heights:
        row_tops.append(top)
        top += height+ROW_GAP+(3 if region_mode else 1 if lane_mode else 0)
    # Keep the last routing/region gutter: non-adjacent connections use it as a
    # horizontal bus rather than crossing unrelated component cards.
    canvas_height = max(1, top)
    for index, node in enumerate(nodes):
        row, col = divmod(index, columns)
        node['x'] = (2 if region_mode else 0)+col*(box_width+gutter)
        node['y'] = row_tops[row]
        node['row'], node['col'] = row, col
        offsets = node.pop('port_offsets')
        for offset, target, label in offsets:
            links.append(dict(source=index, target=target, label=label,
                              x=node['x']+box_width-1, y=node['y']+offset,
                              clickable=True))

    grid = [[' ']*width for _ in range(canvas_height)]

    def write(row, col, value, merge=False):
        for offset, char in enumerate(value):
            x = col+offset
            if 0 <= row < len(grid) and 0 <= x < width:
                grid[row][x] = _merge(grid[row][x], char) if merge else char

    def horizontal(row, start, end):
        lo, hi = sorted((start, end))
        for x in range(lo, hi+1):
            write(row, x, '─', True)

    def vertical(col, start, end):
        lo, hi = sorted((start, end))
        for y in range(lo, hi+1):
            write(y, col, '│', True)

    def corner(horizontal_direction, vertical_direction):
        return {(-1,-1): '┘', (-1,1): '┐',
                (1,-1): '└', (1,1): '┌'}[(horizontal_direction,vertical_direction)]

    def label_edge(row, start, end, label):
        """Place a relationship name directly in a connector's horizontal run."""
        lo,hi = sorted((start,end))
        room = hi-lo-1
        if room < 4:
            return
        value = short(label,room-2)
        write(row,lo+1+(room-len(value))//2,value)

    # Compact grouped rows become subsystem regions. A mixed row still gets a
    # boundary, but its heading says COMPONENTS rather than inventing a group.
    if region_mode:
        for row,row_top in enumerate(row_tops):
            members = nodes[row*columns:(row+1)*columns]
            groups = {node['group'] for node in members if node['group']}
            label = next(iter(groups)) if len(groups)==1 else 'Components'
            left,right = 0,min(canvas_width-1,max(node['x']+node['width'] for node in members)+1)
            top_y,bottom_y = row_top-2,row_top+row_heights[row]
            for x in range(left+1,right):
                write(top_y,x,'╌');write(bottom_y,x,'╌')
            for y in range(top_y+1,bottom_y):
                write(y,left,'┊');write(y,right,'┊')
            write(top_y,left,'╭');write(top_y,right,'╮')
            write(bottom_y,left,'╰');write(bottom_y,right,'╯')
            heading = ' '+short(label.upper(),max(1,right-left-5))+' '
            # Right-align region headings so the first-column vertical handoff
            # can enter through the top border without cutting through text.
            write(top_y,max(left+2,right-len(heading)-2),heading)

    # Adjacent and row-wrapping handoffs form the clean overview. Trace mode adds
    # the selected component's cross-row, return and self edges through row-gap
    # buses and column gutters, without running through component interiors.
    connectors = []
    row_lanes = [0]*len(row_heights)
    for link in links:
        source, target = nodes[link['source']], nodes[link['target']]
        adjacent = (target['row'] == source['row'] and
                    target['col'] == source['col']+1)
        wraps = target['index'] == source['index']+1
        traced = trace is not None and trace in (source['index'],target['index'])
        # The overview draws the nearest authored handoff through each region.
        # F trace adds every direct edge of the selected component on demand,
        # avoiding an unreadable all-edges-at-once architecture.
        if not (all_edges or adjacent or wraps or traced):
            continue
        if adjacent:
            if lane_mode:
                sx = source['x']+source['width']//2
                tx = target['x']+target['width']//2
                connector_y = source['y']-1
                vertical(sx,connector_y,source['y'])
                horizontal(connector_y,sx,tx)
                vertical(tx,connector_y,target['y'])
                label_edge(connector_y,sx,tx-2,link['label'])
                write(connector_y,tx-1,'▶')
                connectors.append(('top',source['y'],sx,target['y'],tx))
            else:
                connector_y = source['y']+2
                horizontal(connector_y, source['x']+source['width']-1, target['x'])
                label_edge(connector_y,source['x']+source['width']-1,target['x'],link['label'])
                connectors.append(('right', connector_y,
                                   source['x']+source['width']-1, target['x']))
            continue
        if wraps:
            sx = source['x']+source['width']//2
            tx = target['x']+target['width']//2
            sy = source['y']+source['height']-1
            ty = target['y']
            bus_y = sy+max(1,(ty-sy)//2)
            vertical(sx,sy,bus_y)
            horizontal(bus_y,sx,tx)
            vertical(tx,bus_y,ty)
            if tx != sx:
                write(bus_y,sx,corner(1 if tx>sx else -1,-1))
                write(bus_y,tx,corner(1 if sx>tx else -1,1))
            label_edge(bus_y,sx,tx,f"[{source['number']}→{target['number']}] {link['label']}")
            connectors.append(('down',sy,sx,ty,tx))
            continue
        lane = row_lanes[source['row']]
        row_lanes[source['row']] += 1
        sx = source['x']+source['width']//2
        sy = source['y']+source['height']-1
        bus_y = (row_tops[source['row']]+row_heights[source['row']]+
                 (1 if region_mode else 0)+(lane % ROW_GAP))
        ty = target['y']+2
        if target['col'] == 0:
            tx = target['x']+target['width']-1
            gutter_x,arrow = min(canvas_width-1,tx+1),'◀'
        else:
            tx = target['x']
            gutter_x,arrow = max(0,tx-1),'▶'
        vertical(sx,sy,bus_y)
        horizontal(bus_y,sx,gutter_x)
        vertical(gutter_x,bus_y,ty)
        horizontal(ty,gutter_x,tx)
        # Replace generic intersections at each turn with directional corners.
        # This keeps traced routes visually crisp instead of looking like a row
        # of ambiguous plus signs.
        if gutter_x != sx:
            write(bus_y,sx,corner(1 if gutter_x>sx else -1,-1))
        if gutter_x != sx and ty != bus_y:
            write(bus_y,gutter_x,corner(1 if sx>gutter_x else -1,
                                       1 if ty>bus_y else -1))
        if tx != gutter_x and ty != bus_y:
            write(ty,gutter_x,corner(1 if tx>gutter_x else -1,
                                    1 if bus_y>ty else -1))
        label_edge(bus_y,sx,gutter_x,link['label'])
        connectors.append(('route',sy,sx,ty,tx,arrow))

    hits = []
    for node in nodes:
        row, col, size = node['y'], node['x'], node['width']
        top_line = '╭' + ('═' if node['database'] else '─')*(size-2) + '╮'
        bottom = '╰' + ('═' if node['database'] else '─')*(size-2) + '╯'
        write(row, col, top_line)
        for offset, value in enumerate(node['body'], 1):
            write(row+offset, col, '│ '+short(value, inner).ljust(size-3)+'│')
        write(row+node['height']-1, col, bottom)
        hits.append(dict(x=col, y=row, width=size, height=node['height'], target=node['index']))
    for connector in connectors:
        if connector[0] == 'right':
            _,row,source_x,target_x = connector
            write(row,source_x,'├');write(row,target_x,'▶')
        elif connector[0] == 'top':
            _,source_y,source_x,target_y,target_x = connector
            write(source_y,source_x,'┴');write(target_y,target_x,'▼')
        elif connector[0] == 'down':
            _,source_y,source_x,target_y,target_x = connector
            write(source_y,source_x,'┬');write(target_y,target_x,'▼')
        else:
            _,source_y,source_x,target_y,target_x,arrow = connector
            write(source_y,source_x,'┬');write(target_y,target_x,arrow)
    for link in links:
        if link['clickable']:
            source = nodes[link['source']]
            hits.append(dict(x=source['x']+1, y=link['y'], width=box_width-2,
                             height=1, target=link['target']))

    sidebar_marks = []
    if sidebar_width:
        left,right = canvas_width+1,width-1
        step_bottom = min(canvas_height-1,len(nodes)+2)
        for x in range(left+1,right):
            write(0,x,'╌');write(step_bottom,x,'╌')
        for row in range(1,step_bottom):
            write(row,left,'┊');write(row,right,'┊')
        write(0,left,'╭');write(0,right,'╮')
        write(step_bottom,left,'╰');write(step_bottom,right,'╯')
        write(0,left+2,' PIPELINE STEPS ')
        for row,(node,step) in enumerate(zip(nodes,doc['flow']),1):
            if row>=step_bottom: break
            citation = node['number']
            symbol = CIRCLED[citation-1] if citation<=len(CIRCLED) else str(citation)
            write(row,left+2,symbol+' '+short(step['label'],sidebar_width-6))
            sidebar_marks.append(dict(row=row,x=left+2,index=node['index'],symbol=symbol))
            hits.append(dict(x=left+1,y=row,width=sidebar_width-2,height=1,target=node['index']))
        legend_top = step_bottom+2
        legend = [' COMPONENT TYPES ', '⟦ ▶ ⟧ input     ⟦ ⚙ ⟧ service',
                  '⟦ ⛁ ⟧ database  ⟦ ◆ ⟧ tool', '⟦ ◇ ⟧ process   ⟦ ■ ⟧ output',
                  '', '+/- zoom   F trace   A all']
        if legend_top+len(legend)<canvas_height:
            legend_bottom=legend_top+len(legend)
            for x in range(left+1,right):
                write(legend_top,x,'╌');write(legend_bottom,x,'╌')
            for row in range(legend_top+1,legend_bottom):
                write(row,left,'┊');write(row,right,'┊')
            write(legend_top,left,'╭');write(legend_top,right,'╮')
            write(legend_bottom,left,'╰');write(legend_bottom,right,'╯')
            for offset,line in enumerate(legend):
                write(legend_top+offset,left+2,short(line,sidebar_width-4))

    rows = [''.join(row).rstrip() for row in grid]
    while rows and not rows[-1]:
        rows.pop()
    return dict(rows=rows, hits=hits, nodes=nodes, rails=len(connectors),
                columns=columns, compact=compact, sidebar=bool(sidebar_width),
                sidebar_marks=sidebar_marks, trace=trace, all_edges=all_edges)


def hit_node(graph, x, y):
    for hit in reversed(graph['hits']):
        if hit['x'] <= x < hit['x']+hit['width'] and hit['y'] <= y < hit['y']+hit['height']:
            return hit['target']
    return None


def move_node(graph, index, direction):
    """Select the nearest component in a visual arrow-key direction."""
    if not graph['nodes']:
        return index
    current = graph['nodes'][index]
    cx = current['x']+current['width']/2
    cy = current['y']+current['height']/2
    candidates = []
    for node in graph['nodes']:
        if node['index'] == index:
            continue
        nx = node['x']+node['width']/2
        ny = node['y']+node['height']/2
        dx, dy = nx-cx, ny-cy
        if ((direction == 'right' and dx > 0) or
            (direction == 'left' and dx < 0) or
            (direction == 'down' and dy > 0) or
            (direction == 'up' and dy < 0)):
            primary, cross = ((abs(dx), abs(dy)) if direction in ('left', 'right')
                              else (abs(dy), abs(dx)))
            candidates.append((primary*4+cross, primary, cross, node['index']))
    return min(candidates)[-1] if candidates else index

"""Dependency-free terminal node cards with routed, source-linked edges.

Nodes follow the authored order, not an invented execution order. Each edge has
its own source port and an interval-allocated rail; narrow panes keep explicit
target links even when a rail cannot fit. Coordinates are local to the canvas.
"""
import textwrap

from workspace_model import resolve_step


def short(text, width):
    return text if len(text) <= width else text[:max(0, width-1)] + '…'


def diagram(doc, width):
    width = max(24, min(width, 200))
    box_width = min(46, max(24, width * 2 // 3))
    inner = box_width - 4
    indices = {step['id']: i for i, step in enumerate(doc['flow'])}
    numbers = {(a['file'], a['id']): i+1 for i, a in enumerate(doc['annotations'])}
    outgoing = [[] for _ in doc['flow']]
    for edge in doc['edges']:
        outgoing[indices[edge['from']]].append((indices[edge['to']], edge['label']))
    nodes, links, y = [], [], 0
    for index, step in enumerate(doc['flow']):
        fi, ai = resolve_step(doc, index)
        note = doc['files'][fi]['annotations'][ai]
        number = numbers[(step['file'], step['annotation'])]
        title = textwrap.wrap(step['label'], inner) or ['']
        if len(title)>2: title[1] = short(title[1],inner-1)+'…'
        body = [f"{step.get('kind', 'process').upper()}  [{index+1}]",
                *title[:2], short(step['file'], inner),
                f"L{note['start_line']}-{note['end_line']}  • citation [{number}]"]
        ports = []
        for target, label in outgoing[index]:
            ports.append((y+len(body)+1, target))
            body.append(short(f'→ [{target+1}] {label}', inner))
        node = dict(index=index, number=number, x=0, y=y, width=box_width,
                    height=len(body)+2, body=body, database=step.get('kind')=='database')
        nodes.append(node)
        links.extend(dict(source=index, target=target, y=row) for row, target in ports)
        y += node['height'] + 2
    if not nodes:
        return dict(rows=[], hits=[], nodes=[], rails=0)
    # Allocate nonoverlapping intervals to rails. A return edge or self-edge
    # works without topological assumptions and without reversing its arrow.
    lanes = []
    for link in sorted(links, key=lambda link: min(link['y'], nodes[link['target']]['y']+1)):
        end = nodes[link['target']]['y']+1
        lo, hi = sorted((link['y'], end))
        lane = next((i for i, last in enumerate(lanes) if last < lo), len(lanes))
        if lane == len(lanes): lanes.append(hi)
        else: lanes[lane] = hi
        link.update(end=end, lane=lane)
    grid = [[' ']*width for _ in range(y-2)]
    # Separate hit rectangles make blank canvas clicks inert, and allow an
    # outgoing link to select its target instead of the containing source node.
    hits = []
    def write(row, col, value):
        for offset, char in enumerate(value):
            if 0 <= row < len(grid) and 0 <= col+offset < width:
                grid[row][col+offset] = char
    for link in links:
        rail = box_width + 2 + link['lane']*3
        if rail >= width: continue
        row, end = link['y'], link['end']
        for yy in range(min(row, end), max(row, end)+1):
            write(yy, rail, '┼' if grid[yy][rail] == '─' else '│')
        for yy in (row, end):
            for xx in range(box_width-1, rail):
                write(yy, xx, '┼' if grid[yy][xx] in '│┼' else '─')
        write(row, rail, '┐' if row < end else '┘')
        write(end, rail, '┘' if row < end else '┐')
        write(end, box_width-1, '◀')
    for node in nodes:
        row, size = node['y'], node['width']
        top = '╭' + '─'*(size-2) + '╮'
        bottom = '╰' + '─'*(size-2) + '╯'
        if node['database']:
            top = '╭' + '═'*(size-2) + '╮'
            bottom = '╰' + '═'*(size-2) + '╯'
        write(row, 0, top)
        for offset, value in enumerate(node['body'], 1):
            # Preserve the inbound arrow through the right border.
            port = grid[row+offset][size-1]
            border = '◀' if port=='◀' else '├' if port=='─' else '│'
            write(row+offset, 0, '│ '+short(value, inner).ljust(size-3)+border)
        write(row+node['height']-1, 0, bottom)
        hits.append(dict(x=0, y=row, width=size, height=node['height'], target=node['index']))
    for link in links:
        hits.append(dict(x=1, y=link['y'], width=box_width-2, height=1, target=link['target']))
    rows = [''.join(row).rstrip() for row in grid]
    return dict(rows=rows, hits=hits, nodes=nodes, rails=len(lanes))


def hit_node(graph, x, y):
    for hit in reversed(graph['hits']):
        if hit['x'] <= x < hit['x']+hit['width'] and hit['y'] <= y < hit['y']+hit['height']:
            return hit['target']
    return None

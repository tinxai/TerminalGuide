"""Archify-themed terminal renderer for source-linked diagrams.

The web reference uses compact, rounded cards inside labelled regions with
orthogonal connectors.  This module recreates that visual grammar with a cell
grid: semantic kind colors, a citation badge on every card, swimlane regions,
short spine arrows, and a compact handoff ledger.  It intentionally avoids the
large staged cards and long reservation lanes of the original terminal draft.

The renderer returns the same interaction metadata shape as the staged renderer
so ``diagram_viewer_v2`` can keep its click-to-zoom and evidence handoff model.
"""
import os
import textwrap

from code_diagram_v2 import (
    BASE, CARD_MUTED, CARD_TEXT, INK, KIND, MUTED,
    blend, compact_relation, draw_parts, new_grid, put, run, short,
)
from code_style import evidence_rgb
from workspace_model import resolve_step

CARD_W = 28
CARD_H = 4
ROW_GAP = 1
MIN_GAP = 8
PANEL_H = 10

LANE = (51, 65, 85)
LANE_LABEL = (251, 191, 36)
ARROW = (148, 163, 184)
FAINT = (71, 85, 105)
SHADOW = (15, 23, 42)
SUSPECT = (248, 113, 113)  # an edge the verify pass could not back with source


def _title_parts(title):
    for dash in (' — ', ' – ', ' - '):
        if dash in title:
            head, tail = title.split(dash, 1)
            return head.strip(), tail.strip()
    return title.strip(), ''


# Archify's edge pills are tiny; prefer up to three words when they fit and
# leave the full authored phrase in the handoff ledger below.
SPINE_VERB = {
    'writes raw': 'writes', 'supplies documents': 'feeds',
    'writes normalized': 'writes', 'feeds quality': 'feeds',
    'keeps records': 'keeps', 'provides examples': 'builds',
    'registers model': 'stores', 'submits request': 'sends',
    'dispatches question': 'routes', 'requests context': 'asks',
    'searches chunks': 'queries', 'returns matches': 'returns',
    'supplies context': 'context', 'loads model': 'loads',
    'creates answer': 'creates', 'returns response': 'returns',
    'updates interface': 'updates', 'records training': 'records',
    'records trace': 'records', 'retains history': 'retains',
    'indexes text': 'indexes',
}


def _phrase(label, width):
    """Reach for the longest one-to-three-word phrase that fits the gap."""
    words = label.split()
    for count in range(min(3, len(words)), 0, -1):
        candidate = ' '.join(words[:count])
        if len(candidate) <= width:
            return candidate
    # A narrow gap cannot hold even one authored word; use the curated verb.
    return short(SPINE_VERB.get(label) or (words[0] if words else label), width)


def _layout_strip(doc, width):
    stages, group_color = [], {}
    for step in doc['flow']:
        group = step.get('group') or 'Ungrouped'
        if group not in group_color:
            group_color[group] = (34, 211, 238)
            stages.append(group)
    # Archify's palette, cycled deterministically for user-authored groups.
    hues = [(34, 211, 238), (52, 211, 153), (167, 139, 250), (251, 191, 36),
            (96, 165, 250), (251, 113, 133), (45, 212, 191), (244, 114, 182)]
    for index, group in enumerate(stages):
        group_color[group] = hues[index % len(hues)]

    hits = []
    nav_x, nav_y = 2, 5
    for index, group in enumerate(stages):
        label = short(f"{index + 1:02d} {group}", 28)
        chip_w = len(label) + 2
        if nav_x + chip_w > width - 2:
            nav_x, nav_y = 2, nav_y + 2
        hits.append(dict(group=group, index=index, label=label,
                         x=nav_x, y=nav_y, width=chip_w, height=1))
        nav_x += chip_w + 3
    return stages, group_color, hits, nav_y


def draw_card(grid, node):
    x, y = node['x'], node['y']
    pal = KIND[node['kind']]
    kind_color = pal['accent']
    accent = node['color']
    highlighted = node['highlighted']
    fill = blend(BASE, kind_color, 0.13 if highlighted else 0.05)
    border = blend(kind_color, BASE, 0.12 if highlighted else 0.62)
    title = CARD_TEXT if highlighted else CARD_MUTED
    body = CARD_MUTED if highlighted else blend(CARD_MUTED, BASE, 0.25)

    for row in range(y, y + CARD_H):
        for col in range(x, x + CARD_W):
            put(grid, col, row, ' ', bg=fill)

    run(grid, x, y, '╭' + '─' * (CARD_W - 2) + '╮', fg=border, bg=fill)
    run(grid, x, y + CARD_H - 1, '╰' + '─' * (CARD_W - 2) + '╯', fg=border, bg=fill)
    for row in range(y + 1, y + CARD_H - 1):
        put(grid, x, row, '│', fg=border, bg=fill)
        put(grid, x + CARD_W - 1, row, '│', fg=border, bg=fill)

    badge = f"[{node['citation']}]"
    badge_x = x + CARD_W - 1 - len(badge)
    label_room = badge_x - (x + 4) - 1
    label = short(node['label'], max(4, label_room))
    put(grid, x + 2, y + 1, pal['icon'], fg=kind_color, bg=fill, bold=True)
    run(grid, x + 4, y + 1, label, fg=title, bg=fill, bold=True,
        link=node['link'])
    run(grid, badge_x, y + 1, badge, fg=INK, bg=accent, bold=True)

    sub = short(f"{node['file']} L{node['start']}-{node['end']}",
                CARD_W - 6)
    run(grid, x + 4, y + 2, sub, fg=body, bg=fill, dim=not highlighted,
        link=node['link'])


def draw_lane(grid, stage, color):
    left, right = stage['left'], stage['right']
    top, bottom = stage['top'], stage['bottom']
    run(grid, left + 1, top, '─' * max(0, right - left - 1), fg=color)
    run(grid, left + 1, bottom, '─' * max(0, right - left - 1), fg=color)
    put(grid, left, top, '╭', fg=color)
    put(grid, right, top, '╮', fg=color)
    put(grid, left, bottom, '╰', fg=color)
    put(grid, right, bottom, '╯', fg=color)
    for row in range(top + 1, bottom):
        put(grid, left, row, '│', fg=color)
        put(grid, right, row, '│', fg=color)

    label = short(stage['label'], max(8, right - left - 8))
    run(grid, left + 2, top, ' ' + label + ' ', fg=LANE_LABEL, bg=BASE, bold=True)


def render(doc, width=None, root_dir=None, fmt='ansi', focus=None, suspect=None):
    suspect = set(suspect or [])  # edge indices the verify pass flagged as unsupported
    if width is None:
        try:
            width = os.get_terminal_size().columns
        except OSError:
            width = 150
    width = max(72, width)
    root_dir = root_dir or doc.get('root', '.')
    usable = width - 4

    stages, group_color, stage_hits, nav_y = _layout_strip(doc, width)
    indices = {step['id']: index for index, step in enumerate(doc['flow'])}
    citations = {(note['file'], note['id']): index + 1
                 for index, note in enumerate(doc['annotations'])}
    citation_by_step = [citations[(step['file'], step['annotation'])]
                        for step in doc['flow']]
    stage_pos = {group: index for index, group in enumerate(stages)}

    focus_group = focus if focus in group_color else None
    focus_node = indices.get(focus) if focus in indices else None
    focus_edge = None
    if isinstance(focus, str) and focus.startswith('edge:'):
        try:
            candidate = int(focus.split(':', 1)[1])
            if 0 <= candidate < len(doc['edges']):
                focus_edge = candidate
        except ValueError:
            pass
    if focus_edge is not None:
        selected = doc['edges'][focus_edge]
        selected_nodes = {indices[selected['from']], indices[selected['to']]}
        visible_indices = list(range(len(doc['flow'])))
    elif focus_node is not None:
        selected_nodes = {focus_node}
        focus_group = doc['flow'][focus_node].get('group') or 'Ungrouped'
        visible_indices = [focus_node]
    elif focus_group is not None:
        selected_nodes = set()
        visible_indices = [index for index, step in enumerate(doc['flow'])
                           if (step.get('group') or 'Ungrouped') == focus_group]
    else:
        selected_nodes = set()
        visible_indices = list(range(len(doc['flow'])))
    visible = set(visible_indices)

    graph_left = 4
    graph_right = width - 5
    card_left = graph_left + 2
    card_right = graph_right - 2
    available = max(CARD_W, card_right - card_left + 1)

    by_stage = {}
    for index in visible_indices:
        group = doc['flow'][index].get('group') or 'Ungrouped'
        by_stage.setdefault(group, []).append(index)
    max_count = max((len(items) for items in by_stage.values()), default=1)
    columns = max(1, min(max_count,
                         (available + MIN_GAP) // (CARD_W + MIN_GAP)))
    gap = ((available - columns * CARD_W) // (columns - 1)
           if columns > 1 else 0)

    # Relationship counts reserve just enough vertical room between lanes.
    cross_by_stage = {}
    for edge in doc['edges']:
        source, target = indices[edge['from']], indices[edge['to']]
        if source not in visible or target not in visible:
            continue
        sg = doc['flow'][source].get('group') or 'Ungrouped'
        tg = doc['flow'][target].get('group') or 'Ungrouped'
        if sg != tg and stage_pos.get(tg) == stage_pos.get(sg, -2) + 1:
            cross_by_stage.setdefault(sg, []).append((source, target))

    layouts, y = [], nav_y + 2
    for stage_index, group in enumerate(stages):
        if group not in by_stage:
            continue
        items = by_stage[group]
        rows = (len(items) + columns - 1) // columns
        top = y
        bottom = top + 1 + (rows - 1) * (CARD_H + ROW_GAP) + CARD_H
        layouts.append(dict(group=group, index=stage_index, items=items,
                            rows=rows, top=top, bottom=bottom,
                            left=graph_left, right=graph_right,
                            label=f"{stage_index + 1:02d} · {group.upper()}"))
        has_next = any(stage_pos.get(later) == stage_index + 1
                       for later in by_stage)
        cross_count = len(cross_by_stage.get(group, [])) if stage_index + 1 in [
            stage_pos.get(later) for later in by_stage] else 0
        if has_next:
            y = bottom + 2 + 2 * cross_count
        else:
            y = bottom + 1
    diagram_bottom = layouts[-1]['bottom'] if layouts else nav_y + 2

    nodes = []
    for stage in layouts:
        for local_index, index in enumerate(stage['items']):
            row, col = divmod(local_index, columns)
            step = doc['flow'][index]
            fi, ai = resolve_step(doc, index)
            note = doc['files'][fi]['annotations'][ai]
            group = step.get('group') or 'Ungrouped'
            rel = step['file']
            abspath = os.path.join(os.path.abspath(root_dir), rel)
            citation = citation_by_step[index]
            highlighted = (focus_edge is None and focus_node is None
                           and focus_group is None) or index in selected_nodes
            color = evidence_rgb(citation)
            if not highlighted:
                color = blend(BASE, color, 0.35)
            nodes.append(dict(
                index=index, id=step['id'], address=f"{stage['index'] + 1:02d}{chr(97 + col)}",
                citation=citation, citation_index=citation - 1,
                kind=step.get('kind', 'process'),
                label=step.get('short_label') or step['label'],
                full_label=step['label'], file=rel,
                start=note['start_line'], end=note['end_line'],
                note=note['note'], quote=note['quote'],
                source_lines=doc['files'][fi].get('lines', [])[
                    note['start_line'] - 1:note['end_line']],
                link=f"file://{abspath}:{note['start_line']}",
                group=group, group_color=group_color[group], color=color,
                highlighted=highlighted, chips=[],
                summary=next((edge['label'] for edge in doc['edges']
                              if edge['from'] == step['id']), 'endpoint'),
                x=card_left + col * (CARD_W + gap),
                y=stage['top'] + 1 + row * (CARD_H + ROW_GAP),
                row=row, col=col, stage=stage_index))
    node_by_index = {node['index']: node for node in nodes}
    node_layout = {node['index']: next(s for s in layouts if s['group'] == node['group'])
                   for node in nodes}

    def step_color(index):
        node = node_by_index.get(index)
        return node['color'] if node else evidence_rgb(citation_by_step[index])

    def label_parts(source, target, suffix='', spaced=False):
        return [
            (f"[{citation_by_step[source]}]", step_color(source), True, False),
            (' → ' if spaced else '→', MUTED, False, True),
            (f"[{citation_by_step[target]}]", step_color(target), True, False),
            (suffix, MUTED, False, True),
        ]

    routed = set()
    spine_routes = []
    edge_hits, edge_cell_hits, relationship_labels = [], [], []
    source_port_map = {}

    def add_cell_hit(edge_index, x, y):
        edge_cell_hits.append(dict(edge=f"edge:{edge_index}", index=edge_index,
                                   x=x, y=y, width=1, height=1))

    # Short spine arrows between neighbouring cards on one row.
    for edge_index, edge in enumerate(doc['edges']):
        source, target = indices[edge['from']], indices[edge['to']]
        if source not in visible or target not in visible or source == target:
            continue
        src, dst = node_by_index[source], node_by_index[target]
        if src['group'] != dst['group'] or src['row'] != dst['row']:
            continue
        if abs(src['col'] - dst['col']) != 1:
            continue
        if dst['col'] > src['col']:
            x0, x1, arrow = src['x'] + CARD_W, dst['x'] - 1, '▶'
        else:
            x0, x1, arrow = src['x'] - 1, dst['x'] + CARD_W, '◀'
        if x1 <= x0:
            continue
        label_width = max(3, x1 - x0 - 1)
        text = _phrase(edge['label'], label_width)
        label_x = x0 + max(1, (x1 - x0 + 1 - len(text)) // 2)
        routed.add(edge_index)
        # Store the geometry; the grid is drawn once its height is known.
        spine_routes.append(
            dict(edge_index=edge_index, source=source, target=target,
                 x0=x0, x1=x1, arrow=arrow, text=text, label_x=label_x,
                 label_y=src['y'] + 1, line_y=src['y'] + 2,
                 color=src['color']))
        source_port_map[source] = dict(index=source, address=src['address'],
                                       x=src['x'] + CARD_W // 2, y=src['y'] + CARD_H)

    # Cross-stage handoffs become orthogonal bridges in the gap between lanes.
    cross_routes = []
    for stage in layouts:
        edges = cross_by_stage.get(stage['group'], [])
        for slot, (source, target) in enumerate(edges):
            src, dst = node_by_index[source], node_by_index[target]
            edge_index = next(i for i, e in enumerate(doc['edges'])
                              if indices[e['from']] == source and indices[e['to']] == target)
            sx = src['x'] + CARD_W // 2
            tx = dst['x'] + CARD_W // 2
            label_y = stage['bottom'] + 1 + 2 * slot
            route_y = label_y + 1
            text = f"[{citation_by_step[source]}]→[{citation_by_step[target]}] " \
                   f"{compact_relation(doc['edges'][edge_index]['label'])}"
            label_x = max(graph_left + 1,
                          min(graph_right - len(text),
                              (sx + tx) // 2 - len(text) // 2))
            cross_routes.append(dict(edge_index=edge_index, source=source,
                                     target=target, sx=sx, tx=tx,
                                     label_y=label_y, route_y=route_y,
                                     label_x=label_x, text=text,
                                     target_top=node_layout[target]['top']))
            routed.add(edge_index)
            source_port_map[source] = dict(index=source, address=src['address'],
                                           x=sx, y=stage['bottom'])
    stage_routes = len(cross_routes)

    # Ledger duplicates only the relationships the map cannot label legibly.
    ledger = []
    for edge_index, edge in enumerate(doc['edges']):
        source, target = indices[edge['from']], indices[edge['to']]
        sg = doc['flow'][source].get('group') or 'Ungrouped'
        tg = doc['flow'][target].get('group') or 'Ungrouped'
        if focus_edge is not None:
            include = edge_index == focus_edge
        elif focus_node is not None:
            include = source == focus_node or target == focus_node
        elif focus_group is not None:
            include = source in visible or target in visible
        else:
            include = sg != tg
        if include:
            ledger.append((source, target, compact_relation(edge['label']), edge_index))

    ledger_top = diagram_bottom + 1
    ledger_h = max(2, len(ledger) + 1)
    panel_top = ledger_top + ledger_h + 1
    panel_w = usable
    total_h = panel_top + PANEL_H + 5
    grid = new_grid(width, total_h)

    # Header
    main, sub = _title_parts(doc['title'])
    run(grid, 2, 0, short(main.upper(), usable - 18), fg=CARD_TEXT, bold=True)
    if width >= 100:
        run(grid, width - 19, 0, 'ARCHIFY / TERMINAL', fg=FAINT, dim=True)
    if sub:
        run(grid, 2, 1, short(sub, usable), fg=MUTED, dim=True)
    if focus_edge is not None:
        edge = doc['edges'][focus_edge]
        source, target = indices[edge['from']], indices[edge['to']]
        scope = [('CONNECTION HIGHLIGHT · ', MUTED, False, True)]
        scope += label_parts(source, target, ' · press 0 to clear highlight', spaced=True)
    elif focus_node is not None:
        scope = [('COMPONENT HIGHLIGHT · ', MUTED, False, True)]
        scope += [(f"[{citation_by_step[focus_node]}]", step_color(focus_node), True, False),
                  (f" {doc['flow'][focus_node]['label']} · press 0 to clear highlight",
                   MUTED, False, True)]
    elif focus_group:
        scope = [(f"STAGE FOCUS · {focus_group} · press 0 to return to system map",
                  MUTED, False, True)]
    else:
        scope = [(f"SYSTEM MAP · {len(doc['flow'])} components · "
                  f"{len(doc['edges'])} relationships", MUTED, False, True)]
    draw_parts(grid, 2, 2, scope, usable)

    run(grid, 2, 4, 'STAGES · click to zoom', fg=MUTED, dim=True)
    for hit in stage_hits:
        color = group_color[hit['group']]
        active = hit['group'] == focus_group
        run(grid, hit['x'], hit['y'], ' ' + hit['label'] + ' ',
            fg=INK if active else blend(color, (255, 255, 255), 0.68),
            bg=color if active else blend(BASE, color, 0.14), bold=active)
        if hit['index'] < len(stage_hits) - 1:
            nxt = stage_hits[hit['index'] + 1]
            if nxt['y'] == hit['y']:
                run(grid, hit['x'] + hit['width'], hit['y'], ' → ', fg=FAINT, dim=True)
            else:
                put(grid, min(width - 3, hit['x'] + hit['width']), hit['y'] + 1,
                    '↓', fg=FAINT, dim=True)

    for stage in layouts:
        draw_lane(grid, stage, LANE)
    for node in nodes:
        draw_card(grid, node)

    # Draw the reserved spine arrows now that cards and lanes exist.
    for route in spine_routes:
        rc = SUSPECT if route['edge_index'] in suspect else route['color']
        for x in range(route['x0'], route['x1']):
            put(grid, x, route['line_y'], '┄', fg=rc)
        put(grid, route['x1'], route['line_y'], route['arrow'],
            fg=rc, bold=True)
        run(grid, route['label_x'], route['label_y'], route['text'],
            fg=rc, bg=BASE, bold=True)
        label_hit = dict(edge=f"edge:{route['edge_index']}",
                         index=route['edge_index'], text=route['text'],
                         x=route['label_x'], y=route['label_y'],
                         width=len(route['text']), height=1,
                         parts=[dict(text=route['text'],
                                     color=rc,
                                     bold=True, dim=False)])
        edge_hits.append(label_hit)
        relationship_labels.append(label_hit)
        add_cell_hit(route['edge_index'], route['x1'], route['line_y'])
        for x in range(route['x0'], route['x1']):
            add_cell_hit(route['edge_index'], x, route['line_y'])

    # Draw cross-stage bridges.
    for route in cross_routes:
        is_suspect = route['edge_index'] in suspect
        color = SUSPECT if is_suspect else node_by_index[route['source']]['color']
        for y in range(node_layout[route['source']]['bottom'],
                       route['route_y']):
            put(grid, route['sx'], y, '┊', fg=color)
            add_cell_hit(route['edge_index'], route['sx'], y)
        if route['sx'] != route['tx']:
            lo, hi = sorted((route['sx'], route['tx']))
            for x in range(lo + 1, hi):
                put(grid, x, route['route_y'], '┄', fg=color)
                add_cell_hit(route['edge_index'], x, route['route_y'])
            put(grid, route['sx'], route['route_y'],
                '└' if route['tx'] > route['sx'] else '┘', fg=color)
            put(grid, route['tx'], route['route_y'],
                '┐' if route['tx'] > route['sx'] else '┌', fg=color)
            add_cell_hit(route['edge_index'], route['sx'], route['route_y'])
            add_cell_hit(route['edge_index'], route['tx'], route['route_y'])
        else:
            put(grid, route['sx'], route['route_y'], '┊', fg=color)
            add_cell_hit(route['edge_index'], route['sx'], route['route_y'])
        for y in range(route['route_y'] + 1, route['target_top'] - 1):
            put(grid, route['tx'], y, '┊', fg=color)
            add_cell_hit(route['edge_index'], route['tx'], y)
        put(grid, route['tx'], route['target_top'] - 1, '▿',
            fg=color, bold=True)
        add_cell_hit(route['edge_index'], route['tx'], route['target_top'] - 1)
        label = route['text']
        run(grid, route['label_x'], route['label_y'], ' ' * len(label), bg=BASE)
        source, target = route['source'], route['target']
        parts = label_parts(source, target,
                            f" {compact_relation(doc['edges'][route['edge_index']]['label'])}")
        if is_suspect:
            parts = [(t, SUSPECT, True, d) for t, c, b, d in parts]
        draw_parts(grid, route['label_x'], route['label_y'], parts,
                   len(label), bg=BASE)
        label_hit = dict(edge=f"edge:{route['edge_index']}",
                         index=route['edge_index'], text=label,
                         x=route['label_x'], y=route['label_y'],
                         width=len(label), height=1,
                         parts=[dict(text=t, color=c, bold=b, dim=d)
                                for t, c, b, d in parts])
        edge_hits.append(label_hit)
        relationship_labels.append(label_hit)

    # Ledger
    ledger_title = ('CONNECTION DETAIL' if focus_edge is not None else
                    'DIRECT CONNECTIONS' if focus_node is not None else
                    'STAGE HANDOFFS' if focus_group is None else 'CONNECTIONS')
    run(grid, 2, ledger_top, ledger_title, fg=MUTED, dim=True)
    for row, (source, target, label, edge_index) in enumerate(ledger, 1):
        source_name = doc['flow'][source].get('short_label') or doc['flow'][source]['label']
        target_name = doc['flow'][target].get('short_label') or doc['flow'][target]['label']
        tail = '  ⚠ unverified' if edge_index in suspect else '  ┄┄'
        parts = label_parts(source, target,
                            f" {source_name} · {label} · {target_name}{tail}")
        if edge_index in suspect:
            parts = [(t, SUSPECT, True, d) for t, c, b, d in parts]
        draw_parts(grid, 2, ledger_top + row, parts, usable)

    # Source evidence panel
    if focus_node is not None:
        sample = node_by_index[focus_node]
    elif focus_edge is not None:
        sample = node_by_index[indices[doc['edges'][focus_edge]['to']]]
    else:
        sample = next((node for node in nodes if node['id'] == 'generator'),
                      nodes[-1] if nodes else None)
    px, py = 2, panel_top
    if sample is not None:
        accent = sample['color']
        frame = blend(accent, BASE, 0.35)
        run(grid, px, py, '╭─ SOURCE EVIDENCE ' + '─' * max(0, panel_w - 20) + '╮',
            fg=frame)
        for row in range(py + 1, py + PANEL_H):
            put(grid, px, row, '│', fg=frame)
            put(grid, px + panel_w - 1, row, '│', fg=frame)
        run(grid, px, py + PANEL_H, '╰' + '─' * (panel_w - 2) + '╯', fg=frame)
        source_w = min(72, max(28, panel_w // 2))
        sx = px + 2
        citation_ref = f"[{sample['citation']}]"
        heading_rest = short(f" {sample['file']}  L{sample['start']}-{sample['end']}  ↗",
                             source_w - len(citation_ref))
        source_heading = citation_ref + heading_rest
        run(grid, sx, py + 1, citation_ref, fg=accent, bold=True,
            link=sample['link'])
        run(grid, sx + len(citation_ref), py + 1, heading_rest,
            fg=blend(accent, CARD_TEXT, 0.7), bold=True, link=sample['link'])
        source_hits = [dict(index=sample['citation_index'], flow_index=sample['index'],
                            x=sx, y=py + 1, width=len(source_heading), height=1)]
        source_lines = sample['source_lines'] or [sample['quote']]
        shown = source_lines[:7]
        for offset, source in enumerate(shown):
            line_number = sample['start'] + offset
            prefix = f"{line_number:>4} │ " if sample['source_lines'] else 'quote │ '
            run(grid, sx, py + 2 + offset,
                short(prefix + source.expandtabs(4), source_w),
                fg=CARD_TEXT, bg=blend(BASE, accent, 0.06))
        if len(source_lines) > len(shown):
            run(grid, sx + 7, py + 9,
                f"… {len(source_lines) - len(shown)} more lines",
                fg=CARD_MUTED, dim=True)
        tx = sx + source_w + 3
        if tx < px + panel_w - 12:
            run(grid, tx, py + 1,
                f"{KIND[sample['kind']]['icon']}  {sample['label']}",
                fg=blend(accent, CARD_TEXT, 0.68), bold=True)
        run(grid, tx, py + 2, 'VERIFIED ANNOTATION', fg=frame, bold=True)
        note_width = max(12, px + panel_w - tx - 2)
        for offset, line in enumerate(textwrap.wrap(sample['note'], note_width)[:4]):
            run(grid, tx, py + 3 + offset, line, fg=CARD_MUTED)
        run(grid, tx, py + 8, short(f"next → {sample.get('summary', 'endpoint')}",
                                   note_width),
            fg=blend(accent, CARD_TEXT, 0.62), bold=True)
    else:
        source_hits = []

    legend_y = py + PANEL_H + 1
    run(grid, 2, legend_y, 'LEGEND', fg=CARD_TEXT, bold=True)
    run(grid, 2, legend_y + 1,
        '▣ semantic type   [n] citation number + color   ─▶ relationship   ● stage',
        fg=MUTED, dim=True)
    lx = 2
    for key, pal in KIND.items():
        run(grid, lx, legend_y + 2, pal['icon'] + ' ' + key + '  ', fg=pal['accent'])
        lx += len(key) + 4
    if suspect:
        run(grid, lx + 2, legend_y + 2, '⚠ unverified edge', fg=SUSPECT, bold=True)
    run(grid, 2, legend_y + 3,
        'click stage/card to zoom · click line to highlight · click source ↗ for evidence',
        fg=MUTED, dim=True)

    out = serialize_html(grid) if fmt == 'html' else serialize(grid)
    node_hits = [dict(index=node['index'], id=node['id'],
                      address=node['address'], citation=node['citation'],
                      citation_index=node['citation_index'],
                      group=node['group'], x=node['x'], y=node['y'],
                      width=CARD_W, height=CARD_H)
                 for node in nodes]
    return out, dict(nodes=nodes, node_hits=node_hits, stage_hits=stage_hits,
                     edge_hits=edge_hits, edge_cell_hits=edge_cell_hits,
                     routed_edge_ids=sorted(routed),
                     labeled_route_edges=sorted(routed),
                     relationship_labels=relationship_labels,
                     source_ports=list(source_port_map.values()),
                     route_crossings=[], crossing_policy='orthogonal-lanes',
                     corridor_counts=dict(left=0, right=0),
                     source_hits=source_hits, stages=stages,
                     focus=focus, focus_group=focus_group, focus_node=focus_node,
                     focus_edge=focus_edge, columns=columns, width=width,
                     height=total_h, connectors=len(doc['edges']),
                     stage_routes=stage_routes)



# Imported late to keep the public render function above easy to scan.
from code_diagram_v2 import serialize, serialize_html  # noqa: E402

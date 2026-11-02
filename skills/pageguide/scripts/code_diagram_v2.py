"""Tier 1 + Tier 2 proof-of-concept renderer for source-linked diagrams.

Zero dependency. Everything here is "emit a Unicode codepoint or an escape
sequence" — no libraries, no image process, no browser. It is a *standalone*
render pass: it never imports or mutates code_diagram.py (the shipping ASCII
renderer) so the two can be printed side by side and compared.

What it demonstrates
--------------------
Tier 1 — visual leap, low risk:
  * 24-bit truecolor "material" cards: a colored header bar per component kind,
    a soft tinted body fill, and a drop shadow for depth.
  * Typographic hierarchy: bold component name, dim file path, dim edge summary.
  * Group colour coding: each subsystem gets a hue, shown as a left tick + dot.
  * OSC 8 hyperlinks: the "file · Lx-Ly ↗" line is a real clickable link that
    opens the source at that line. The terminal handles the jump.

Tier 2 — the differentiator:
  * Braille-subpixel curved connectors (2x4 dots per cell) replacing hand-packed
    ASCII bus routing — smooth cubic curves at 4x the resolution.
  * A source-evidence panel showing the selected component's real immutable
    source lines, annotation and exact file range inside the diagram.

Everything adapts to the terminal's own background (no global fill is set), so a
light terminal still reads correctly; a production build would gate the fancy
layers on a capability probe and fall back to code_diagram.py.
"""
import os
import textwrap

from workspace_model import resolve_step
from code_style import evidence_rgb

# --- geometry ---------------------------------------------------------------
CARD_W = 30
CARD_H = 6
GAP = 6           # horizontal room between cards; labels use their own lane
VGAP = 6          # vertical room between rows for connectors + group header
ROUTE_GUTTER = 8  # symmetric side corridors for cross-stage handoffs
MARGIN = 2

# --- palette ----------------------------------------------------------------
BASE = (17, 17, 20)      # the dark we tint toward (never painted as a global bg)
INK = (15, 15, 18)       # dark text placed on a bright accent header
SHADOW = (38, 38, 44)    # drop-shadow cell colour
MUTED = (156, 160, 176)  # chrome / secondary text on dark surfaces
CARD_TEXT = (248, 249, 252)
CARD_MUTED = (202, 207, 220)

KIND = {
    'input':    dict(icon='◉', name='INPUT',    accent=(165, 180, 199)),
    'service':  dict(icon='⚙', name='SERVICE',  accent=(52, 211, 153)),
    'database': dict(icon='⛁', name='DATABASE', accent=(167, 139, 250)),
    'tool':     dict(icon='◆', name='TOOL',     accent=(251, 191, 36)),
    'process':  dict(icon='◇', name='PROCESS',  accent=(96, 165, 250)),
    'output':   dict(icon='■', name='OUTPUT',   accent=(251, 113, 133)),
}

# Archify's cool stage accents, used for the clickable stage strip.
GROUP_HUES = [(34, 211, 238), (52, 211, 153), (167, 139, 250), (251, 191, 36),
              (96, 165, 250), (251, 113, 133)]
# Braille dot bit per (dx, dy) inside a 2-wide x 4-tall cell.
KEEP = object()


def blend(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


# --- cell grid --------------------------------------------------------------
def new_grid(width, height):
    return [[dict(ch=' ', fg=None, bg=None, bold=False, dim=False, link=None)
             for _ in range(width)] for _ in range(height)]


def put(grid, x, y, ch=KEEP, fg=KEEP, bg=KEEP, bold=KEEP, dim=KEEP, link=KEEP):
    if not (0 <= y < len(grid) and 0 <= x < len(grid[0])):
        return
    cell = grid[y][x]
    if ch is not KEEP:
        cell['ch'] = ch
    if fg is not KEEP:
        cell['fg'] = fg
    if bg is not KEEP:
        cell['bg'] = bg
    if bold is not KEEP:
        cell['bold'] = bold
    if dim is not KEEP:
        cell['dim'] = dim
    if link is not KEEP:
        cell['link'] = link


def run(grid, x, y, text, **style):
    for offset, char in enumerate(text):
        put(grid, x + offset, y, char, **style)


def short(text, width):
    return text if len(text) <= width else text[:max(0, width - 1)] + '…'


def draw_parts(grid, x, y, parts, width, bg=BASE):
    """Draw colored text segments, clipping the tail to ``width`` cells."""
    remaining = max(0, width)
    offset = 0
    for text, color, bold, dim in parts:
        if remaining <= 0:
            break
        chunk = text if len(text) <= remaining else short(text, remaining)
        run(grid, x + offset, y, chunk, fg=color, bg=bg, bold=bold, dim=dim)
        offset += len(chunk)
        remaining -= len(chunk)


def compact_relation(text):
    """Keep relationship copy scannable: one verb, optionally one object."""
    return ' '.join(text.split()[:2])


def part_letter(index):
    """Return stable a..z, aa.. labels for a component within its stage."""
    value, result = index + 1, ''
    while value:
        value, remainder = divmod(value - 1, 26)
        result = chr(ord('a') + remainder) + result
    return result


# --- card -------------------------------------------------------------------
def draw_card(grid, node):
    x, y, w, h = node['x'], node['y'], CARD_W, CARD_H
    pal = KIND[node['kind']]
    accent = node['color']
    # Keep component identity in the accent bar while using a dark tinted body;
    # this preserves readable text across every saturated component color.
    fill = blend(BASE, accent, 0.16)
    title = CARD_TEXT
    inner = x + 2
    body_w = w - 4

    # drop shadow (only into empty cells so it reads as depth, not a block)
    for row in range(y + 1, y + h + 1):
        if grid[row][x + w]['bg'] is None:
            put(grid, x + w, row, ' ', bg=SHADOW)
    for col in range(x + 1, x + w + 1):
        if grid[y + h][col]['bg'] is None:
            put(grid, col, y + h, ' ', bg=SHADOW)

    # body fill
    for row in range(y, y + h):
        for col in range(x, x + w):
            put(grid, col, row, ' ', bg=fill)

    # header bar (accent) with kind + index badge
    for col in range(x, x + w):
        put(grid, col, y, ' ', bg=accent)
    run(grid, inner, y, f"{pal['icon']}  {pal['name']}", fg=INK, bg=accent, bold=True)
    # The card badge and every visible relationship reference use the same
    # global citation number and evidence color. Stage-local addresses remain
    # layout metadata rather than reader-facing identifiers.
    badge = f"[{node['citation']}]"
    run(grid, x + w - 2 - len(badge), y, badge, fg=INK, bg=accent, bold=True)
    if node['group_color']:
        put(grid, x + w - 2, y, '●', fg=INK, bg=accent)

    # component name (bold, up to two lines)
    name_lines = textwrap.wrap(node['label'], body_w)[:2] or ['']
    for i, line in enumerate(name_lines):
        run(grid, inner, y + 1 + i, short(line, body_w), fg=title, bg=fill, bold=True)

    # file · Lx-Ly  as an OSC 8 hyperlink, with a ↗ affordance
    loc = short(f"{node['file']} · L{node['start']}-{node['end']}", body_w - 2)
    run(grid, inner, y + 3, loc, fg=blend(accent, (255, 255, 255), 0.68),
        bg=fill, link=node['link'])
    put(grid, inner + body_w - 1, y + 3, '↗', fg=accent, bg=fill, link=node['link'])

    # edge summary / self-loop badge, with compact chips for back/cross edges
    lead = '↻ ' if node['self_loop'] else '→ '
    chips = node.get('chips') or []
    chip_texts = [chip['text'] for chip in chips]
    chip_str = ('  ⋯' + ' '.join(chip_texts)) if chip_texts else ''
    summary = short(lead + node['summary'], max(4, body_w - len(chip_str)))
    run(grid, inner, y + 4, summary, fg=CARD_MUTED, bg=fill)
    if chips:
        parts = [('  ⋯', CARD_MUTED, False, True)]
        for chip_index, chip in enumerate(chips):
            if chip_index:
                parts.append((' ', CARD_MUTED, False, True))
            parts.append((chip['text'], chip['color'], True, False))
        draw_parts(grid, inner + max(0, body_w - len(chip_str)), y + 4,
                   parts, min(body_w, len(chip_str)), bg=fill)

    # group color dot, bottom-right
    if node['group_color']:
        put(grid, x + w - 3, y + 5, '●', fg=node['group_color'], bg=fill)


# --- main render ------------------------------------------------------------
def render_staged(doc, width=None, root_dir=None, fmt='ansi', focus=None):
    """Render the overview or a semantic zoom of one stage/component.

    ``focus`` accepts a group name or flow-node id. The viewer uses the returned
    hit regions to turn ordinary clicks into a staged overview → stage → node
    zoom without inventing a second diagram model.
    """
    if width is None:
        try:
            width = os.get_terminal_size().columns
        except OSError:
            width = 150
    # Use the complete terminal width. Wide panes spread cards apart instead of
    # preserving a fixed desktop-sized canvas with unused space on the right.
    width = max(CARD_W + MARGIN * 2 + ROUTE_GUTTER * 2, width)
    root_dir = root_dir or doc.get('root', '.')
    usable = width - MARGIN * 2
    layout_left = MARGIN + ROUTE_GUTTER
    layout_usable = max(CARD_W, usable - ROUTE_GUTTER * 2)

    # Groups are reader-facing stages. Preserve first appearance so the stage
    # strip and the authored flow always agree.
    stages = []
    group_color = {}
    for step in doc['flow']:
        group = step.get('group') or 'Ungrouped'
        if group not in group_color:
            group_color[group] = GROUP_HUES[len(group_color) % len(GROUP_HUES)]
            stages.append(group)

    indices = {step['id']: i for i, step in enumerate(doc['flow'])}
    citation_numbers = {(a['file'], a['id']): i + 1
                        for i, a in enumerate(doc['annotations'])}
    citation_by_step = [citation_numbers[(step['file'], step['annotation'])]
                        for step in doc['flow']]
    # A component address combines its stage and position inside that stage:
    # 03a, 03b, … . Keep it as layout metadata; reader-facing references use
    # the global citation number and its evidence color.
    part_addresses = {}
    stage_offsets = {}
    for index, step in enumerate(doc['flow']):
        group = step.get('group') or 'Ungrouped'
        offset = stage_offsets.get(group, 0)
        part_addresses[index] = f"{stages.index(group) + 1:02d}{part_letter(offset)}"
        stage_offsets[group] = offset + 1
    outgoing = [[] for _ in doc['flow']]
    for edge_index, edge in enumerate(doc['edges']):
        source, target = indices[edge['from']], indices[edge['to']]
        # Connections deliberately share one visual treatment. Dashed versus
        # solid must not imply an undocumented semantic distinction.
        outgoing[source].append((target, compact_relation(edge['label']), 'dashed', edge_index))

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
        # Keep the system map in place. Edge selection is a highlight state,
        # not another isolated panel with a different spatial arrangement.
        visible_indices = list(range(len(doc['flow'])))
    elif focus_node is not None:
        visible_indices = [focus_node]
        focus_group = doc['flow'][focus_node].get('group') or 'Ungrouped'
    elif focus_group is not None:
        visible_indices = [i for i, step in enumerate(doc['flow'])
                           if (step.get('group') or 'Ungrouped') == focus_group]
    else:
        visible_indices = list(range(len(doc['flow'])))
    visible = set(visible_indices)
    count = len(visible_indices)
    max_stage_width = 1
    contiguous = 0
    previous_group = None
    for index in visible_indices:
        group = doc['flow'][index].get('group') or 'Ungrouped'
        contiguous = contiguous + 1 if group == previous_group else 1
        max_stage_width = max(max_stage_width, contiguous)
        previous_group = group
    columns = max(1, min(count, max_stage_width,
                         (layout_usable + 1) // (CARD_W + 1)))
    column_gap = (max(1, (layout_usable - columns * CARD_W) // (columns - 1))
                  if columns > 1 else GAP)

    # Lay out a clickable stage strip above the graph. Narrow panes wrap chips;
    # this changes TOP rather than clipping the diagram.
    stage_hits = []
    nav_x, nav_y = MARGIN, 4
    for stage_index, group in enumerate(stages):
        label = short(f"{stage_index + 1:02d} {group}", 23)
        chip_w = len(label) + 2
        if nav_x + chip_w > width - MARGIN:
            nav_x, nav_y = MARGIN, nav_y + 2
        stage_hits.append(dict(group=group, index=stage_index, label=label,
                               x=nav_x, y=nav_y, width=chip_w, height=1))
        nav_x += chip_w + 3
    diagram_top = nav_y + 3
    row_stride = CARD_H + VGAP + 8  # stage title + relationship underline + route lanes

    # Never mix stages in one visual row. Each contiguous authored group starts
    # on a fresh row, then wraps internally when it has more members than columns.
    placements = [None] * count
    row_cursor = 0
    block_start = 0
    while block_start < count:
        block_group = doc['flow'][visible_indices[block_start]].get('group') or 'Ungrouped'
        block_end = block_start
        while (block_end + 1 < count and
               (doc['flow'][visible_indices[block_end + 1]].get('group') or 'Ungrouped') == block_group):
            block_end += 1
        block_count = block_end - block_start + 1
        block_rows = (block_count + columns - 1) // columns
        for block_pos in range(block_count):
            stage_row, pos = divmod(block_pos, columns)
            col = pos if stage_row % 2 == 0 else columns - 1 - pos
            placements[block_start + block_pos] = (row_cursor + stage_row, col)
        row_cursor += block_rows
        block_start = block_end + 1
    layout_row_count = row_cursor

    nodes = []
    for local_index, index in enumerate(visible_indices):
        step = doc['flow'][index]
        fi, ai = resolve_step(doc, index)
        note = doc['files'][fi]['annotations'][ai]
        # Serpentine layout keeps consecutive handoffs short while retaining the
        # authored global indices used by source citations and relationship chips.
        row, col = placements[local_index]
        rel = step['file']
        abspath = os.path.join(os.path.abspath(root_dir), rel)
        self_loop = any(target == index for target, _, _, _ in outgoing[index])
        forward = [(target, label) for target, label, _, _ in outgoing[index] if target != index]
        summary = (forward[0][1] if forward else
                   (outgoing[index][0][1] if outgoing[index] else 'endpoint'))
        group = step.get('group') or 'Ungrouped'
        highlighted = focus_edge is None or index in selected_nodes
        citation = citation_by_step[index]
        component_color = evidence_rgb(citation)
        if not highlighted:
            component_color = blend(BASE, component_color, 0.28)
        nodes.append(dict(
            index=index, local_index=local_index, id=step['id'], highlighted=highlighted,
            address=part_addresses[index], citation=citation, citation_index=citation - 1,
            kind=step.get('kind', 'process'),
            label=step.get('short_label') or step['label'], full_label=step['label'],
            file=rel, start=note['start_line'], end=note['end_line'],
            note=note['note'], quote=note['quote'],
            source_lines=doc['files'][fi].get('lines', [])[note['start_line'] - 1:note['end_line']],
            link=f"file://{abspath}:{note['start_line']}",
            summary=summary, self_loop=self_loop,
            group=group, group_color=group_color[group],
            color=component_color,
            x=layout_left + col * (CARD_W + column_gap),
            y=diagram_top + row * row_stride + 3,
            row=row, col=col))
    node_by_index = {node['index']: node for node in nodes}

    def step_color(index):
        node = node_by_index.get(index)
        return node['color'] if node is not None else evidence_rgb(citation_by_step[index])

    def citation_pair_parts(source, target, suffix):
        return [
            (f"[{citation_by_step[source]}]", step_color(source), True, False),
            ('→', MUTED, False, True),
            (f"[{citation_by_step[target]}]", step_color(target), True, False),
            (suffix, MUTED, False, True),
        ]

    def edge_class(src, dst):
        if (dst['local_index'] == src['local_index'] + 1 and dst['row'] == src['row']
                and abs(dst['col'] - src['col']) == 1):
            return 'adj'
        if (dst['local_index'] == src['local_index'] + 1 and dst['row'] == src['row'] + 1
                and dst['col'] == src['col']):
            return 'wrap'
        return 'chip'

    # Clean braille is reserved for the visible linear spine + row wraps. Back,
    # cross-stage and off-focus edges remain explicit numbered references.
    for node in nodes:
        chips = []
        for target, _, _, _ in outgoing[node['index']]:
            if target == node['index']:
                continue
            dst = node_by_index.get(target)
            if dst is None or edge_class(node, dst) == 'chip':
                icon = '↩' if target < node['index'] else '→'
                chips.append(dict(text=f"{icon}[{citation_by_step[target]}]",
                                  color=step_color(target)))
        node['chips'] = chips

    row_count = layout_row_count
    diagram_bottom = diagram_top + row_count * row_stride + 1

    # A compact relationship ledger keeps labels readable when long rails would
    # turn a terminal canvas into spaghetti. Overview/stage views list handoffs;
    # component focus lists every direct incoming and outgoing relationship.
    ledger = []
    for edge_index, edge in enumerate(doc['edges']):
        source, target = indices[edge['from']], indices[edge['to']]
        source_group = doc['flow'][source].get('group') or 'Ungrouped'
        target_group = doc['flow'][target].get('group') or 'Ungrouped'
        if focus_edge is not None:
            include = edge_index == focus_edge
        elif focus_node is not None:
            include = source == focus_node or target == focus_node
        else:
            include = source_group != target_group and (
                focus_group is None or source in visible or target in visible)
        if include:
            ledger.append((source, target, compact_relation(edge['label']), 'dashed', edge_index))
    handoff_top = diagram_bottom + 1
    handoff_h = max(2, len(ledger) + 1)

    # --- semantic focus / real source-evidence panel ------------------------
    panel_top = handoff_top + handoff_h + 1
    panel_w = usable
    panel_h = 12
    total_h = panel_top + panel_h + 7

    grid = new_grid(width, total_h)

    # title block + interactive stage map
    run(grid, MARGIN, 0, short(doc['title'], usable), fg=(245, 245, 250), bold=True)
    clear_hint = ' · press 0 to clear highlight'
    if focus_edge is not None:
        edge = doc['edges'][focus_edge]
        source_index, target_index = indices[edge['from']], indices[edge['to']]
        scope_parts = [
            ('CONNECTION HIGHLIGHT · ', MUTED, False, True),
            (f"[{citation_by_step[source_index]}]", step_color(source_index), True, False),
            (' → ', MUTED, False, True),
            (f"[{citation_by_step[target_index]}]", step_color(target_index), True, False),
            (clear_hint, MUTED, False, True),
        ]
    elif focus_node is not None:
        scope_parts = [
            ('COMPONENT HIGHLIGHT · ', MUTED, False, True),
            (f"[{citation_by_step[focus_node]}]", step_color(focus_node), True, False),
            (f" {doc['flow'][focus_node]['label']}{clear_hint}", MUTED, False, True),
        ]
    elif focus_group:
        scope_parts = [(f"STAGE FOCUS · {focus_group} · press 0 to return to system map",
                        MUTED, False, True)]
    else:
        scope_parts = [(f"SYSTEM MAP · {len(doc['flow'])} components · "
                        f"{len(doc['edges'])} connections", MUTED, False, True)]
    draw_parts(grid, MARGIN, 1, scope_parts, usable)
    run(grid, MARGIN, 3, 'STAGES · click to zoom', fg=MUTED, dim=True)
    for hit in stage_hits:
        color = group_color[hit['group']]
        active = hit['group'] == focus_group
        run(grid, hit['x'], hit['y'], ' ' + hit['label'] + ' ',
            fg=INK if active else blend(color, (255, 255, 255), 0.65),
            bg=color if active else blend(BASE, color, 0.18), bold=active)
        if hit['index'] < len(stage_hits) - 1:
            next_hit = stage_hits[hit['index'] + 1]
            if next_hit['y'] == hit['y']:
                run(grid, hit['x'] + hit['width'], hit['y'], ' → ', fg=MUTED, dim=True)
            else:
                put(grid, min(width - MARGIN - 1, hit['x'] + hit['width']),
                    hit['y'] + 1, '↓', fg=MUTED, dim=True)

    # Stage lanes mirror the large bounded regions in the visual reference. Rows
    # belonging to the same contiguous stage share one frame rather than looking
    # like unrelated cards floating on the canvas.
    row_groups = [next(node['group'] for node in nodes if node['row'] == row)
                  for row in range(row_count)]
    lane_bounds = {}
    lane_headings = []
    graph_left = max(0, layout_left - 1)
    graph_right = max(graph_left + CARD_W, width - MARGIN - ROUTE_GUTTER - 1)
    lane_start = 0
    while lane_start < row_count:
        group = row_groups[lane_start]
        lane_end = lane_start
        while lane_end + 1 < row_count and row_groups[lane_end + 1] == group:
            lane_end += 1
        top_y = diagram_top + lane_start * row_stride
        bottom_y = diagram_top + lane_end * row_stride + CARD_H + 6
        left, right = graph_left, graph_right
        color = group_color[group]
        frame = blend(color, BASE, 0.45)
        run(grid, left + 1, top_y, '─' * max(0, right - left - 1), fg=frame)
        run(grid, left + 1, bottom_y, '─' * max(0, right - left - 1), fg=frame)
        put(grid, left, top_y, '╭', fg=frame); put(grid, right, top_y, '╮', fg=frame)
        put(grid, left, bottom_y, '╰', fg=frame); put(grid, right, bottom_y, '╯', fg=frame)
        for lane_y in range(top_y + 1, bottom_y):
            put(grid, left, lane_y, '│', fg=frame)
            put(grid, right, lane_y, '│', fg=frame)
        lane_bounds[group] = (top_y, bottom_y)
        stage_number = stages.index(group) + 1
        heading = short(f" STAGE {stage_number:02d} / {group.upper()} ", usable - 4)
        heading_color = blend(color, (255, 255, 255), 0.62)
        run(grid, graph_left + 2, top_y, heading,
            fg=heading_color, bg=BASE, bold=True)
        lane_headings.append((graph_left + 2, top_y, heading, heading_color))
        lane_start = lane_end + 1

    # Relationships use one consistent cell-aligned dashed route language.
    # Cross-stage edges reserve corridors outside stage frames.
    arrows, edge_labels, handoff_labels, stage_paths, edge_hits = [], [], [], [], []
    source_ports = {}
    # Converging relationships get separate entry ports. Their colors therefore
    # remain distinct all the way to the target instead of merging into one rail.
    incoming_counts = {}
    target_port_offsets = {}
    for edge_index, edge in enumerate(doc['edges']):
        target_index = indices[edge['to']]
        rank = incoming_counts.get(target_index, 0)
        incoming_counts[target_index] = rank + 1
        distance = (rank // 2 + 1) * 3
        offset = -distance if rank % 2 == 0 else distance
        target_port_offsets[edge_index] = offset
    handoff_slots = {}
    target_slots = {}
    source_slots = {}
    stage_route_count = 0
    corridor_channels = max(1, ROUTE_GUTTER - 3)
    corridor_counts = {'left': 0, 'right': 0}
    for node in nodes:
        for target, label, edge_style, edge_index in outgoing[node['index']]:
            if target == node['index'] or target not in visible:
                continue
            dst = node_by_index[target]
            cls = edge_class(node, dst)
            source_slot = source_slots.get(node['index'], 0)
            source_slots[node['index']] = source_slot + 1
            if node['group'] != dst['group'] or cls in ('adj', 'wrap'):
                source_ports[node['index']] = dict(
                    index=node['index'], address=node['address'],
                    x=node['x'] + CARD_W // 2, y=node['y'] + CARD_H)
            accent = node['color']
            color = blend(accent, BASE, 0.3)
            if node['group'] != dst['group']:
                down = dst['row'] > node['row']
                source_stage = stages.index(node['group']) + 1
                target_stage = stages.index(dst['group']) + 1
                adjacent_stages = abs(target_stage - source_stage) == 1
                slot_key = ((min(source_stage, target_stage), max(source_stage, target_stage)),
                            'down' if down else 'up')
                slot = handoff_slots.get(slot_key, 0) % 5
                handoff_slots[slot_key] = handoff_slots.get(slot_key, 0) + 1
                target_side = 'top' if down else 'bottom'
                target_key = (dst['group'], target_side)
                target_slot = target_slots.get(target_key, 0) % 5
                target_slots[target_key] = target_slots.get(target_key, 0) + 1
                stage_route_count += 1
                source_x = (node['x'] + CARD_W // 2) * 2
                target_x = (dst['x'] + CARD_W // 2 + target_port_offsets[edge_index]) * 2
                source_y = (node['y'] + CARD_H) * 4
                source_lane = (lane_bounds[node['group']][1] + 1 + slot) * 4
                if down:
                    target_lane = (lane_bounds[dst['group']][0] - 1 - target_slot) * 4
                    target_y = dst['y'] * 4
                    arrow = (target_x // 2, dst['y'] - 1, '▾', accent)
                else:
                    target_lane = (lane_bounds[dst['group']][1] + max(1, 5 - target_slot)) * 4
                    target_y = (dst['y'] + CARD_H) * 4
                    arrow = (target_x // 2, dst['y'] + CARD_H, '▴', accent)
                if adjacent_stages and down:
                    # Adjacent stages share the gap between their frames. Route
                    # directly between endpoint columns instead of taking every
                    # handoff through the far-right trunk.
                    route_y = source_lane
                    points = [(source_x, source_y), (source_x, route_y),
                              (target_x, route_y), (target_x, target_y)]
                    left = min(source_x, target_x) // 2
                    right = max(source_x, target_x) // 2
                    arrow_mark = '▷' if edge_style == 'dashed' else '▶'
                    relation_parts = citation_pair_parts(
                        node['index'], target, f" {label} {arrow_mark}")
                    relation = ''.join(part[0] for part in relation_parts)
                    label_room = right - left - 2
                    label_y = route_y // 4
                    if label_room >= len(relation):
                        label_x = left + max(1, (right - left - len(relation)) // 2)
                    else:
                        # Vertically aligned endpoints get a label beside their
                        # route rather than a detached caption at the far left.
                        label_x = source_x // 2 + 2
                else:
                    # Only stage-skipping relationships use the reserved side
                    # corridor; these are rare and need a clear bypass around
                    # every intermediate lane.
                    source_cell, target_cell = source_x // 2, target_x // 2
                    # Exit through the side nearest the source. This distributes
                    # long routes across both gutters instead of dragging every
                    # relationship to the right edge.
                    left_cost = abs(source_cell - graph_left)
                    right_cost = abs(graph_right - source_cell)
                    side = 'left' if left_cost <= right_cost else 'right'
                    channel_slot = corridor_counts[side] % corridor_channels
                    corridor_counts[side] += 1
                    channel_x = (graph_left - 2 - channel_slot if side == 'left'
                                 else graph_right + 2 + channel_slot)
                    channel_px = channel_x * 2
                    points = [(source_x, source_y), (source_x, source_lane),
                              (channel_px, source_lane), (channel_px, target_lane),
                              (target_x, target_lane), (target_x, target_y)]
                    arrow_mark = '▷' if edge_style == 'dashed' else '▶'
                    relation_parts = citation_pair_parts(
                        node['index'], target, f" {label} {arrow_mark}")
                    relation = ''.join(part[0] for part in relation_parts)
                    horizontal_segments = [
                        (source_cell, channel_x, source_lane // 4),
                        (channel_x, target_cell, target_lane // 4),
                    ]
                    seg_start, seg_end, label_y = max(
                        horizontal_segments, key=lambda segment: abs(segment[1] - segment[0]))
                    seg_left, seg_right = sorted((seg_start, seg_end))
                    label_x = seg_left + max(1, (seg_right - seg_left - len(relation)) // 2)
                char_points = [(x // 2, y // 4) for x, y in points]
                stage_paths.append((char_points, color, edge_style, edge_index,
                                    node['index'], edge_index == focus_edge))
                if edge_style == 'dashed':
                    arrow = (*arrow[:2], {'▾': '▿', '▴': '▵'}.get(arrow[2], arrow[2]), arrow[3])
                arrows.append(arrow)
                handoff_labels.append((label_x, label_y, relation_parts, edge_index))
                for (x0, y0), (x1, y1) in zip(char_points, char_points[1:]):
                    edge_hits.append(dict(edge=f"edge:{edge_index}", index=edge_index,
                                          x=min(x0, x1), y=min(y0, y1),
                                          width=max(1, abs(x1 - x0) + 1),
                                          height=max(1, abs(y1 - y0) + 1)))
            elif cls == 'adj':
                # Every relationship leaves through the card's single bottom
                # stem. Multiple outgoing edges share that stem, then branch in
                # separate lanes instead of growing several independent ports.
                source_x = node['x'] + CARD_W // 2
                target_x = dst['x'] + CARD_W // 2 + target_port_offsets[edge_index]
                source_y = node['y'] + CARD_H
                route_y = source_y + 1 + source_slot
                target_y = dst['y'] + CARD_H
                char_points = [(source_x, source_y), (source_x, route_y),
                               (target_x, route_y), (target_x, target_y)]
                stage_paths.append((char_points, color, 'dashed', edge_index,
                                    node['index'], edge_index == focus_edge))
                arrows.append((target_x, target_y, '▵', accent))
                relation = short(label + ' ▷', CARD_W + 2)
                midpoint = (source_x + target_x) // 2
                # Keep the caption immediately above its actual route. The line
                # now reads as an underline instead of a detached top caption.
                edge_labels.append((midpoint - len(relation) // 2, route_y - 1,
                                    [(relation, accent, True, False)], edge_index))
                for (x0, y0), (x1, y1) in zip(char_points, char_points[1:]):
                    edge_hits.append(dict(edge=f"edge:{edge_index}", index=edge_index,
                                          x=min(x0, x1), y=min(y0, y1),
                                          width=max(1, abs(x1 - x0) + 1),
                                          height=max(1, abs(y1 - y0) + 1)))
            elif cls == 'wrap':
                source_x = node['x'] + CARD_W // 2
                target_x = dst['x'] + CARD_W // 2 + target_port_offsets[edge_index]
                source_y = node['y'] + CARD_H
                route_y = source_y + 1 + source_slot
                target_y = dst['y']
                char_points = [(source_x, source_y), (source_x, route_y),
                               (target_x, route_y), (target_x, target_y)]
                stage_paths.append((char_points, color, 'dashed', edge_index,
                                    node['index'], edge_index == focus_edge))
                arrows.append((target_x, target_y - 1, '▿', accent))
                relation = short(label + ' ▷', CARD_W + 2)
                span_left, span_right = sorted((source_x, target_x))
                label_x = (span_left + max(1, (span_right - span_left - len(relation)) // 2)
                           if span_right > span_left else source_x + 2)
                edge_labels.append((label_x, route_y,
                                    [(relation, accent, True, False)], edge_index))
                for (x0, y0), (x1, y1) in zip(char_points, char_points[1:]):
                    edge_hits.append(dict(edge=f"edge:{edge_index}", index=edge_index,
                                          x=min(x0, x1), y=min(y0, y1),
                                          width=max(1, abs(x1 - x0) + 1),
                                          height=max(1, abs(y1 - y0) + 1)))

    # Paths use crisp cell-aligned box drawing. Connection masks
    # produce real corners/intersections instead of dotted parallel braille rails.
    route_cells = {}
    LEFT, RIGHT, UP, DOWN = 1, 2, 4, 8
    for path_order, (points, route_color, route_style, edge_index, source_index, selected_path) in enumerate(stage_paths):
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if y0 == y1:
                lo, hi = sorted((x0, x1))
                for x in range(lo, hi + 1):
                    mask = (LEFT if x > lo else 0) | (RIGHT if x < hi else 0)
                    sources = route_cells.setdefault((x, y0), {})
                    old_mask, _, _, _, old_selected, edge_indices = sources.get(
                        source_index, (0, route_color, route_style, path_order, False, set()))
                    sources[source_index] = (
                        old_mask | mask, route_color, route_style, path_order,
                        old_selected or selected_path, edge_indices | {edge_index})
            else:
                lo, hi = sorted((y0, y1))
                for y in range(lo, hi + 1):
                    mask = (UP if y > lo else 0) | (DOWN if y < hi else 0)
                    sources = route_cells.setdefault((x0, y), {})
                    old_mask, _, _, _, old_selected, edge_indices = sources.get(
                        source_index, (0, route_color, route_style, path_order, False, set()))
                    sources[source_index] = (
                        old_mask | mask, route_color, route_style, path_order,
                        old_selected or selected_path, edge_indices | {edge_index})
    route_glyph = {
        LEFT | RIGHT: '─', UP | DOWN: '│', RIGHT | DOWN: '┌',
        LEFT | DOWN: '┐', RIGHT | UP: '└', LEFT | UP: '┘',
        LEFT | RIGHT | DOWN: '┬', LEFT | RIGHT | UP: '┴',
        RIGHT | UP | DOWN: '├', LEFT | UP | DOWN: '┤',
        LEFT | RIGHT | UP | DOWN: '┼',
    }
    route_crossings = []
    edge_cell_hits = []
    for (route_x, route_y), source_routes in route_cells.items():
        contributions = list(source_routes.items())
        if len(contributions) > 1:
            # Never fuse differently colored sources into a junction. A straight
            # horizontal route gets the visible overpass while the vertical line
            # pauses for one cell, making the crossing clearly non-connecting.
            route_crossings.append(dict(
                x=route_x, y=route_y,
                sources=[f"[{citation_by_step[index]}]" for index, _ in contributions]))
            highlighted_routes = [item for item in contributions if item[1][4]]
            straight_horizontal = [item for item in contributions
                                   if item[1][0] == LEFT | RIGHT]
            source_index, selected = ((highlighted_routes or straight_horizontal or contributions)[-1])
        else:
            source_index, selected = contributions[0]
        mask, route_color, route_style, _, selected_path, edge_indices = selected
        glyph = route_glyph.get(mask, '·')
        if route_style == 'dashed':
            glyph = {LEFT | RIGHT: '┄', UP | DOWN: '┊'}.get(mask, glyph)
        if 0 <= route_y < total_h and 0 <= route_x < width:
            put(grid, route_x, route_y, glyph, fg=route_color)
            if len(edge_indices) == 1:
                visible_edge = next(iter(edge_indices))
                edge_cell_hits.append(dict(edge=f"edge:{visible_edge}", index=visible_edge,
                                           x=route_x, y=route_y, width=1, height=1))
    # A route may enter through the same columns used by a stage title. Restore
    # title text after routing so no connector cuts a heading in half.
    for heading_x, heading_y, heading, heading_color in lane_headings:
        run(grid, heading_x, heading_y, heading,
            fg=heading_color, bg=BASE, bold=True)

    # Every rendered route owns a visible one/two-word description. Keep the
    # IDs in metadata so coverage is testable rather than merely aspirational.
    routed_edge_ids = sorted({path[3] for path in stage_paths})
    labeled_route_edges = sorted({item[3] for item in edge_labels + handoff_labels})
    # Relationship text gets its own lane between each adjacent pair. Citation
    # references keep their own color so number and color travel together.
    relationship_labels = []
    for label_x, label_y, parts, edge_index in edge_labels + handoff_labels:
        label = ''.join(part[0] for part in parts)
        label_x = max(graph_left + 1, min(graph_right - len(label) - 1, label_x))
        for offset in range(len(label)):
            put(grid, label_x + offset, label_y, ' ', bg=BASE)
        draw_parts(grid, label_x, label_y, parts, len(label), bg=BASE)
        label_hit = dict(edge=f"edge:{edge_index}", index=edge_index,
                         text=label, x=label_x, y=label_y,
                         width=len(label), height=1,
                         parts=[dict(text=text, color=color, bold=bold, dim=dim)
                                for text, color, bold, dim in parts])
        relationship_labels.append(label_hit)
        edge_hits.append(label_hit)

    # cards on top
    for node in nodes:
        draw_card(grid, node)

    # arrow heads at each drawn connector's entry edge (may sit on a shadow cell)
    for ax, ay, glyph, color in arrows:
        if 0 <= ay < total_h and 0 <= ax < width and grid[ay][ax]['bg'] in (None, SHADOW):
            put(grid, ax, ay, glyph, fg=color, bg=None)

    # The ledger exposes labels that cannot fit on compact long rails.
    ledger_title = ('CONNECTION DETAIL' if focus_edge is not None else
                    'DIRECT CONNECTIONS' if focus_node is not None else 'STAGE HANDOFFS')
    run(grid, MARGIN, handoff_top, ledger_title, fg=MUTED, dim=True)
    for row, (source, target, label, edge_style, _) in enumerate(ledger, 1):
        line_style = '┄┄'
        source_name = doc['flow'][source].get('short_label') or doc['flow'][source]['label']
        target_name = doc['flow'][target].get('short_label') or doc['flow'][target]['label']
        parts = citation_pair_parts(
            source, target,
            f" {source_name} · {label} · {target_name}  {line_style}")
        draw_parts(grid, MARGIN, handoff_top + row, parts, usable)

    # --- real source evidence panel -----------------------------------------
    if focus_node is not None:
        sample = node_by_index[focus_node]
    elif focus_edge is not None:
        sample = node_by_index[indices[doc['edges'][focus_edge]['to']]]
    else:
        sample = nodes[13] if len(nodes) > 13 else nodes[-1]
    px, py = MARGIN, panel_top
    accent = sample['color']
    frame = blend(accent, BASE, 0.4)
    run(grid, px, py, '┌─ ', fg=frame)
    panel_title = ' SOURCE EVIDENCE '
    run(grid, px + 3, py, panel_title, fg=blend(accent, CARD_TEXT, 0.7), bold=True)
    title_end = px + 3 + len(panel_title)
    run(grid, title_end, py, '─' * max(0, px + panel_w - title_end - 1) + '┐', fg=frame)
    for row in range(py + 1, py + panel_h):
        put(grid, px, row, '│', fg=frame)
        put(grid, px + panel_w - 1, row, '│', fg=frame)
    run(grid, px, py + panel_h, '└' + '─' * (panel_w - 2) + '┘', fg=frame)

    source_w = min(72, max(28, panel_w // 2))
    sx = px + 2
    citation_ref = f"[{sample['citation']}]"
    heading_rest = short(
        f" {sample['file']}  L{sample['start']}-{sample['end']}  ↗",
        source_w - len(citation_ref))
    source_heading = citation_ref + heading_rest
    run(grid, sx, py + 1, citation_ref, fg=accent, bold=True, link=sample['link'])
    run(grid, sx + len(citation_ref), py + 1, heading_rest,
        fg=blend(accent, CARD_TEXT, 0.7), bold=True, link=sample['link'])
    source_hits = [dict(index=sample['citation_index'], flow_index=sample['index'],
                        x=sx, y=py + 1, width=len(source_heading), height=1)]
    source_lines = sample['source_lines'] or [sample['quote']]
    shown = source_lines[:9]
    for offset, source in enumerate(shown):
        line_number = sample['start'] + offset
        prefix = f"{line_number:>4} │ " if sample['source_lines'] else 'quote │ '
        row_text = short(prefix + source.expandtabs(4), source_w)
        run(grid, sx, py + 2 + offset, row_text, fg=CARD_TEXT,
            bg=blend(BASE, accent, 0.08))
    if len(source_lines) > len(shown):
        run(grid, sx + 7, py + 10, f"… {len(source_lines) - len(shown)} more lines",
            fg=CARD_MUTED, dim=True)

    tx = sx + source_w + 3
    if tx < px + panel_w - 12:
        run(grid, tx, py + 1, f"{KIND[sample['kind']]['icon']}  {sample['label']}",
            fg=blend(accent, CARD_TEXT, 0.68), bold=True)
        run(grid, tx, py + 2, 'VERIFIED ANNOTATION', fg=frame, bold=True)
        note_width = max(12, px + panel_w - tx - 2)
        note_lines = textwrap.wrap(sample['note'], note_width)[:5]
        for offset, line in enumerate(note_lines):
            run(grid, tx, py + 3 + offset, line, fg=CARD_MUTED)
        run(grid, tx, py + 9, short(f"next → {sample['summary']}", note_width),
            fg=blend(accent, CARD_TEXT, 0.62), bold=True)

    # Legend explains all three visual channels: component identity, semantic
    # kind and relationship notation.
    legend_y = py + panel_h + 1
    run(grid, MARGIN, legend_y, 'LEGEND', fg=(245, 245, 250), bold=True)
    run(grid, MARGIN, legend_y + 1, '■ citation number + evidence color   ● stage color',
        fg=MUTED, dim=True)
    lx = MARGIN
    for key, pal in KIND.items():
        run(grid, lx, legend_y + 2, f"{pal['icon']} ", fg=pal['accent'])
        run(grid, lx + 2, legend_y + 2, f"{key}  ", fg=MUTED, dim=True)
        lx += 2 + len(key) + 2
    run(grid, MARGIN, legend_y + 3,
        '┄┄ relationship ▷   shared output stem   color-safe crossing   click line to highlight',
        fg=MUTED, dim=True)

    out = serialize_html(grid) if fmt == 'html' else serialize(grid)
    node_hits = [dict(index=node['index'], id=node['id'], address=node['address'],
                      citation=node['citation'], citation_index=node['citation_index'], group=node['group'],
                      x=node['x'], y=node['y'], width=CARD_W, height=CARD_H)
                 for node in nodes]
    return out, dict(nodes=nodes, node_hits=node_hits, stage_hits=stage_hits,
                     edge_hits=edge_hits, edge_cell_hits=edge_cell_hits,
                     routed_edge_ids=routed_edge_ids,
                     labeled_route_edges=labeled_route_edges,
                     relationship_labels=relationship_labels,
                     source_ports=list(source_ports.values()),
                     route_crossings=route_crossings,
                     crossing_policy='horizontal-overpass',
                     corridor_counts=corridor_counts,
                     source_hits=source_hits, stages=stages,
                     focus=focus, focus_group=focus_group, focus_node=focus_node,
                     focus_edge=focus_edge, columns=columns, width=width,
                     height=total_h, connectors=len(doc['edges']),
                     stage_routes=stage_route_count)


# --- Archify terminal render -------------------------------------------------
def render(doc, width=None, root_dir=None, fmt='ansi', focus=None, suspect=None):
    """Archify-themed terminal render: compact cards, swimlanes and orthogonals."""
    from code_diagram_archify import render as render_archify
    return render_archify(doc, width=width, root_dir=root_dir, fmt=fmt,
                          focus=focus, suspect=suspect)


# --- ANSI serialization -----------------------------------------------------
def serialize(grid):
    width = len(grid[0])
    out = []
    for row in grid:
        last = width - 1
        while last >= 0 and row[last]['ch'] == ' ' and row[last]['bg'] is None:
            last -= 1
        cur = (None, None, False, False)
        link = None
        line = []
        for x in range(last + 1):
            cell = row[x]
            if cell['link'] != link:
                if link is not None:
                    line.append('\x1b]8;;\x1b\\')
                if cell['link'] is not None:
                    line.append(f"\x1b]8;;{cell['link']}\x1b\\")
                link = cell['link']
            state = (cell['fg'], cell['bg'], cell['bold'], cell['dim'])
            if state != cur:
                parts = ['0']
                if cell['fg']:
                    parts.append('38;2;%d;%d;%d' % cell['fg'])
                if cell['bg']:
                    parts.append('48;2;%d;%d;%d' % cell['bg'])
                if cell['bold']:
                    parts.append('1')
                if cell['dim']:
                    parts.append('2')
                line.append('\x1b[' + ';'.join(parts) + 'm')
                cur = state
            line.append(cell['ch'])
        if link is not None:
            line.append('\x1b]8;;\x1b\\')
        line.append('\x1b[0m')
        out.append(''.join(line))
    return '\n'.join(out)


def html_page(doc, width=151, root_dir=None, suspect=None):
    """A standalone, viewable HTML document of the diagram — the same cell grid
    as the terminal, served so a browser shows exactly what the pane emits."""
    frag, meta = render(doc, width=width, root_dir=root_dir, fmt='html', suspect=suspect)
    return f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PageGuide Diagram · Tier 1 + Tier 2</title>
<style>
  :root {{ color-scheme: dark;
    --bg:#0c0c0f; --panel:#0e0e12; --edge:#1e1e24;
    --fg:#c9c9d4; --muted:#8a8c99; --faint:#70727f; --title:#f3f3f8; }}
  html,body {{ margin:0; background:var(--bg); color:var(--fg);
    font-family:"SF Mono",ui-monospace,Menlo,Consolas,monospace; }}
  .wrap {{ padding:24px 16px 40px; }}
  header, footer, .scroll {{ max-width:1120px; margin:0 auto; }}
  h1 {{ font:600 15px/1.3 ui-sans-serif,system-ui,sans-serif; letter-spacing:.3px;
    color:var(--title); margin:0 0 6px; }}
  p.sub {{ font:400 13px/1.55 ui-sans-serif,system-ui,sans-serif; color:var(--muted);
    margin:0 0 16px; max-width:70ch; }}
  p.sub b {{ color:var(--fg); font-weight:600; }}
  .scroll {{ overflow-x:auto; border:1px solid var(--edge); border-radius:10px;
    background:var(--panel); padding:16px 18px;
    box-shadow:0 10px 40px rgba(0,0,0,.45); }}
  pre {{ margin:0; font-size:12.5px; line-height:1.18; white-space:pre; }}
  a.src {{ color:inherit; text-decoration:underline; text-underline-offset:2px;
    text-decoration-color:rgba(255,255,255,.35); }}
  footer {{ margin-top:16px; font:400 12px/1.6 ui-sans-serif,system-ui,sans-serif; color:var(--faint); }}
  footer code {{ color:#a9abb8; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>PageGuide · Tier 1 + Tier 2 proof of concept</h1>
    <p class="sub">A faithful copy of the <b>terminal</b> render — truecolor material cards, a serpentine
    of braille connectors, in-card reference chips for back/cross edges, and real cited source lines.
    {meta['width']} cols · {meta['columns']} columns · {meta['connectors']} connections.
    Each <b>file · Lx-Ly ↗</b> is an OSC&nbsp;8 source link.</p>
  </header>
  <div class="scroll"><pre>{frag}</pre></div>
  <footer>Generated from <code>code_diagram_v2.py</code> via the real cell grid. In a truecolor terminal
  (iTerm2 / Kitty / WezTerm / VSCode) the links are Ctrl/Cmd-clickable to open source.</footer>
</div>
</body>
</html>'''


def _esc(ch):
    return {'&': '&amp;', '<': '&lt;', '>': '&gt;'}.get(ch, ch)


def serialize_html(grid):
    """Faithful HTML of the same cell grid: a <pre> of styled spans. OSC 8 links
    become <a> so the browser view shows exactly what the terminal renders."""
    width = len(grid[0])
    rows = []
    for row in grid:
        last = width - 1
        while last >= 0 and row[last]['ch'] == ' ' and row[last]['bg'] is None:
            last -= 1
        spans, buf, key = [], [], None

        def flush():
            if not buf:
                return
            fg, bg, bold, dim, link = key
            style = [f'color:rgb{fg}' if fg else 'color:#c9c9d4']
            if bg:
                style.append(f'background:rgb{bg}')
            if bold:
                style.append('font-weight:700')
            if dim:
                style.append('opacity:.62')
            text = ''.join(buf)
            if link:
                spans.append(f'<a class="src" href="{link}" title="{link}" '
                             f'style="{";".join(style)}">{text}</a>')
            else:
                spans.append(f'<span style="{";".join(style)}">{text}</span>')

        for x in range(last + 1):
            c = row[x]
            k = (c['fg'], c['bg'], c['bold'], c['dim'], c['link'])
            if k != key:
                flush()
                buf, key = [], k
            buf.append(_esc(c['ch']))
        flush()
        rows.append(''.join(spans) or '&nbsp;')
    return '\n'.join(rows)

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
  * Half-block inline evidence image (2 vertical pixels per cell via ▀ + fg/bg),
    portable everywhere, no Sixel/Kitty needed — shown inside a sample
    "hover preview" panel to illustrate the tooltip design.

Everything adapts to the terminal's own background (no global fill is set), so a
light terminal still reads correctly; a production build would gate the fancy
layers on a capability probe and fall back to code_diagram.py.
"""
import os
import textwrap

from workspace_model import resolve_step

# --- geometry ---------------------------------------------------------------
CARD_W = 30
CARD_H = 6
GAP = 9           # horizontal room between cards for connectors
VGAP = 6          # vertical room between rows for connectors + group header
MARGIN = 2
TOP = 3

# --- palette ----------------------------------------------------------------
BASE = (17, 17, 20)      # the dark we tint toward (never painted as a global bg)
INK = (15, 15, 18)       # dark text placed on a bright accent header
SHADOW = (38, 38, 44)    # drop-shadow cell colour
MUTED = (120, 122, 134)  # dim chrome / secondary text

KIND = {
    'input':    dict(icon='▶', name='INPUT',    accent=(45, 212, 191)),
    'service':  dict(icon='⚙', name='SERVICE',  accent=(96, 165, 250)),
    'database': dict(icon='⛁', name='DATABASE', accent=(245, 158, 11)),
    'tool':     dict(icon='◆', name='TOOL',     accent=(192, 132, 252)),
    'process':  dict(icon='◇', name='PROCESS',  accent=(129, 140, 248)),
    'output':   dict(icon='■', name='OUTPUT',   accent=(244, 114, 182)),
}

GROUP_HUES = [(45, 212, 191), (96, 165, 250), (192, 132, 252), (244, 114, 182),
              (245, 158, 11), (129, 140, 248)]

# Braille dot bit per (dx, dy) inside a 2-wide x 4-tall cell.
BRAILLE = {(0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04, (0, 3): 0x40,
           (1, 0): 0x08, (1, 1): 0x10, (1, 2): 0x20, (1, 3): 0x80}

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


# --- braille connector layer ------------------------------------------------
def _pixel(bits, colors, px, py, color):
    if px < 0 or py < 0:
        return
    key = (px // 2, py // 4)
    bits[key] = bits.get(key, 0) | BRAILLE[(px % 2, py % 4)]
    colors[key] = color


def _curve(bits, colors, p0, p1, color, orient='h'):
    """Sample a cubic bezier with horizontal (flow) or vertical (wrap) handles."""
    (x0, y0), (x1, y1) = p0, p1
    if orient == 'h':
        direction = 1 if x1 >= x0 else -1
        bow = max(10, abs(x1 - x0) * 0.45) * direction
        cx0, cy0 = x0 + bow, y0
        cx1, cy1 = x1 - bow, y1
    else:
        bow = max(8, abs(y1 - y0) * 0.6)
        cx0, cy0 = x0, y0 + bow
        cx1, cy1 = x1, y1 - bow
    steps = max(16, int((abs(x1 - x0) + abs(y1 - y0)) / 1.2))
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        bx = (mt**3 * x0 + 3 * mt**2 * t * cx0 + 3 * mt * t**2 * cx1 + t**3 * x1)
        by = (mt**3 * y0 + 3 * mt**2 * t * cy0 + 3 * mt * t**2 * cy1 + t**3 * y1)
        _pixel(bits, colors, round(bx), round(by), color)


# --- mock evidence screenshot (Tier 2 half-block demo) ----------------------
def _mock_screenshot(w, h):
    """A tiny synthetic 'browser' image so the half-block path has pixels to show.

    Real builds feed this an actual claude-in-chrome PNG; here it is generated so
    the proof of concept is self-contained.
    """
    page = [[(248, 249, 252) for _ in range(w)] for _ in range(h)]

    def rect(x0, y0, x1, y1, color):
        for y in range(max(0, y0), min(h, y1)):
            for x in range(max(0, x0), min(w, x1)):
                page[y][x] = color

    def disc(cx, cy, r, color):
        for y in range(max(0, cy - r), min(h, cy + r + 1)):
            for x in range(max(0, cx - r), min(w, cx + r + 1)):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r * r:
                    page[y][x] = color

    rect(0, 0, w, 3, (37, 99, 235))             # browser chrome
    rect(2, 1, 5, 2, (191, 219, 254))           # traffic lights
    rect(7, 1, w - 2, 2, (219, 234, 254))       # address bar
    rect(4, 6, w - 4, 7, (209, 213, 219))       # heading rule
    disc(int(w * 0.30), int(h * 0.55), 5, (249, 115, 22))  # the "orange"
    rect(int(w * 0.52), int(h * 0.42), w - 5, int(h * 0.52), (209, 213, 219))
    rect(int(w * 0.52), int(h * 0.58), w - 12, int(h * 0.66), (209, 213, 219))
    rect(int(w * 0.52), int(h * 0.74), w - 8, int(h * 0.86), (34, 197, 94))  # CTA
    return page


def draw_image(grid, x, y, pixels):
    """Half-block renderer: top pixel -> fg, bottom pixel -> bg, char '▀'."""
    h = len(pixels)
    for row in range(0, h, 2):
        top = pixels[row]
        bottom = pixels[row + 1] if row + 1 < h else [None] * len(top)
        for col, _ in enumerate(top):
            put(grid, x + col, y + row // 2, '▀', fg=top[col], bg=bottom[col])


# --- card -------------------------------------------------------------------
def draw_card(grid, node):
    x, y, w, h = node['x'], node['y'], CARD_W, CARD_H
    pal = KIND[node['kind']]
    accent = pal['accent']
    fill = blend(accent, BASE, 0.14)
    title = blend(accent, (245, 245, 250), 0.55)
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
    badge = f"[{node['index'] + 1}]"
    run(grid, x + w - 2 - len(badge), y, badge, fg=INK, bg=accent, bold=True)
    if node['group_color']:
        put(grid, x + w - 2, y, '●', fg=INK, bg=accent)

    # component name (bold, up to two lines)
    name_lines = textwrap.wrap(node['label'], body_w)[:2] or ['']
    for i, line in enumerate(name_lines):
        run(grid, inner, y + 1 + i, short(line, body_w), fg=title, bg=fill, bold=True)

    # file · Lx-Ly  as an OSC 8 hyperlink, with a ↗ affordance
    loc = short(f"{node['file']} · L{node['start']}-{node['end']}", body_w - 2)
    run(grid, inner, y + 3, loc, fg=blend(accent, (255, 255, 255), 0.35),
        bg=fill, dim=True, link=node['link'])
    put(grid, inner + body_w - 1, y + 3, '↗', fg=accent, bg=fill, link=node['link'])

    # edge summary / self-loop badge, with compact chips for back/cross edges
    lead = '↻ ' if node['self_loop'] else '→ '
    chips = node.get('chips') or []
    chip_str = ('  ⋯' + ' '.join(chips)) if chips else ''
    summary = short(lead + node['summary'], max(4, body_w - len(chip_str)))
    run(grid, inner, y + 4, summary, fg=MUTED, bg=fill, dim=True)
    if chip_str:
        run(grid, inner + body_w - len(chip_str), y + 4, chip_str,
            fg=blend(accent, (255, 255, 255), 0.3), bg=fill, dim=True)

    # group color dot, bottom-right
    if node['group_color']:
        put(grid, x + w - 3, y + 5, '●', fg=node['group_color'], bg=fill)


# --- main render ------------------------------------------------------------
def render(doc, width=None, root_dir=None, fmt='ansi'):
    if width is None:
        try:
            width = os.get_terminal_size().columns
        except OSError:
            width = 150
    width = max(CARD_W + MARGIN * 2, min(width, 220))
    root_dir = root_dir or doc.get('root', '.')

    count = len(doc['flow'])
    usable = width - MARGIN * 2
    columns = max(1, min(count, (usable + GAP) // (CARD_W + GAP)))

    # group -> stable colour by first appearance
    group_color = {}
    for step in doc['flow']:
        g = step.get('group')
        if g and g not in group_color:
            group_color[g] = GROUP_HUES[len(group_color) % len(GROUP_HUES)]

    indices = {step['id']: i for i, step in enumerate(doc['flow'])}
    outgoing = [[] for _ in doc['flow']]
    for edge in doc['edges']:
        outgoing[indices[edge['from']]].append((indices[edge['to']], edge['label']))

    nodes = []
    for index, step in enumerate(doc['flow']):
        fi, ai = resolve_step(doc, index)
        note = doc['files'][fi]['annotations'][ai]
        # Serpentine layout: reverse odd rows so the pipeline snakes and each
        # row-wrap is a short vertical hop on the row's outer edge.
        row, pos = divmod(index, columns)
        col = pos if row % 2 == 0 else (columns - 1 - pos)
        rel = step['file']
        abspath = os.path.join(os.path.abspath(root_dir), rel)
        self_loop = any(t == index for t, _ in outgoing[index])
        forward = [(t, l) for t, l in outgoing[index] if t != index]
        summary = (forward[0][1] if forward else
                   (outgoing[index][0][1] if outgoing[index] else 'endpoint'))
        nodes.append(dict(
            index=index, kind=step.get('kind', 'process'), label=step['label'],
            file=rel, start=note['start_line'], end=note['end_line'],
            link=f"file://{abspath}:{note['start_line']}",
            summary=summary, self_loop=self_loop,
            group=step.get('group', ''), group_color=group_color.get(step.get('group'), None),
            x=MARGIN + col * (CARD_W + GAP),
            y=TOP + row * (CARD_H + VGAP) + 1,
            row=row, col=col))

    def edge_class(src, dst):
        if (dst['index'] == src['index'] + 1 and dst['row'] == src['row']
                and abs(dst['col'] - src['col']) == 1):
            return 'adj'
        if (dst['index'] == src['index'] + 1 and dst['row'] == src['row'] + 1
                and dst['col'] == src['col']):
            return 'wrap'
        return 'chip'

    # Clean braille is reserved for the linear spine + row wraps. Back and cross
    # edges become compact in-card reference chips instead of long drawn rails —
    # the same "nearby draws, distant references" rule the ASCII renderer uses.
    for node in nodes:
        chips = []
        for target, _ in outgoing[node['index']]:
            if target == node['index']:
                continue
            if edge_class(node, nodes[target]) == 'chip':
                chips.append(('↩' if target < node['index'] else '→') + str(target + 1))
        node['chips'] = chips

    row_count = (count + columns - 1) // columns
    diagram_bottom = TOP + row_count * (CARD_H + VGAP) + 1

    # --- hover-preview panel (Tier 2 tooltip + half-block evidence) ----------
    img = _mock_screenshot(36, 18)
    panel_top = diagram_bottom + 2
    panel_w = min(usable, 36 + 4 + 40)
    panel_h = 12
    total_h = panel_top + panel_h + 3

    grid = new_grid(width, total_h)

    # title block
    run(grid, MARGIN, 0, short(doc['title'], usable), fg=(245, 245, 250), bold=True)
    run(grid, MARGIN, 1,
        short(f"Tier 1 + 2 proof of concept · {count} components · {len(doc['edges'])} connections", usable),
        fg=MUTED, dim=True)

    # group header per row (one subsystem per row in this manifest)
    for r in range(row_count):
        first = nodes[r * columns]
        g = first['group']
        if not g:
            continue
        gy = TOP + r * (CARD_H + VGAP)
        color = first['group_color'] or MUTED
        put(grid, MARGIN, gy, '▎', fg=color)
        run(grid, MARGIN + 2, gy, short(g.upper(), usable - 2), fg=blend(color, (255, 255, 255), 0.3), dim=True)

    # braille connectors (drawn first, merged into empty cells only)
    bits, colors = {}, {}
    arrows = []
    for node in nodes:
        for target, _ in outgoing[node['index']]:
            if target == node['index']:
                continue
            dst = nodes[target]
            cls = edge_class(node, dst)
            accent = KIND[node['kind']]['accent']
            color = blend(accent, BASE, 0.3)
            if cls == 'adj':
                rightward = dst['col'] > node['col']
                sy = (node['y'] + CARD_H // 2) * 4
                ty = (dst['y'] + CARD_H // 2) * 4
                if rightward:
                    sx, tx = (node['x'] + CARD_W) * 2, dst['x'] * 2
                    arrows.append((dst['x'] - 1, dst['y'] + CARD_H // 2, '▸', accent))
                else:
                    sx, tx = node['x'] * 2, (dst['x'] + CARD_W) * 2
                    arrows.append((dst['x'] + CARD_W, dst['y'] + CARD_H // 2, '◂', accent))
                _curve(bits, colors, (sx, sy), (tx, ty), color, 'h')
            elif cls == 'wrap':
                sx = (node['x'] + CARD_W // 2) * 2
                sy = (node['y'] + CARD_H) * 4
                tx = (dst['x'] + CARD_W // 2) * 2
                ty = dst['y'] * 4
                _curve(bits, colors, (sx, sy), (tx, ty), color, 'v')
                arrows.append((dst['x'] + CARD_W // 2, dst['y'] - 1, '▾', accent))

    for (cx, cy), b in bits.items():
        if 0 <= cy < total_h and 0 <= cx < width and grid[cy][cx]['ch'] == ' ' and grid[cy][cx]['bg'] is None:
            put(grid, cx, cy, chr(0x2800 + b), fg=colors[(cx, cy)])

    # cards on top
    for node in nodes:
        draw_card(grid, node)

    # arrow heads at each drawn connector's entry edge (may sit on a shadow cell)
    for ax, ay, glyph, color in arrows:
        if 0 <= ay < total_h and 0 <= ax < width and grid[ay][ax]['bg'] in (None, SHADOW):
            put(grid, ax, ay, glyph, fg=color, bg=None)

    # --- hover preview panel -------------------------------------------------
    sample = nodes[13] if len(nodes) > 13 else nodes[-1]   # "Summary generator"
    px, py = MARGIN, panel_top
    # panel frame
    frame = blend(MUTED, BASE, 0.4)
    run(grid, px, py, '┌─ ', fg=frame)
    run(grid, px + 3, py, ' TIER 2 · HOVER PREVIEW ', fg=(245, 245, 250), bold=True)
    run(grid, px + 27, py, '─' * (panel_w - 28) + '┐', fg=frame)
    for row in range(py + 1, py + panel_h):
        put(grid, px, row, '│', fg=frame)
        put(grid, px + panel_w - 1, row, '│', fg=frame)
    run(grid, px, py + panel_h, '└' + '─' * (panel_w - 2) + '┘', fg=frame)

    draw_image(grid, px + 2, py + 1, img)   # 36x18 px -> 36 cols x 9 rows

    tx = px + 2 + 36 + 3
    accent = KIND[sample['kind']]['accent']
    run(grid, tx, py + 1, f"{KIND[sample['kind']]['icon']}  {sample['label']}",
        fg=blend(accent, (245, 245, 250), 0.5), bold=True)
    run(grid, tx, py + 2, f"{sample['file']} · L{sample['start']}-{sample['end']}  ↗",
        fg=MUTED, dim=True, link=sample['link'])
    run(grid, tx, py + 4, 'EVIDENCE', fg=frame, dim=True)
    run(grid, tx, py + 5, 'browser screenshot (half-block,', fg=MUTED, dim=True)
    run(grid, tx, py + 6, 'no Sixel/Kitty needed)', fg=MUTED, dim=True)
    run(grid, tx, py + 8, f"backs → {sample['summary']}", fg=blend(accent, (255, 255, 255), 0.4))

    # legend
    legend_y = py + panel_h + 1
    lx = MARGIN
    run(grid, lx, legend_y, 'kinds: ', fg=MUTED, dim=True)
    lx += 7
    for key, pal in KIND.items():
        run(grid, lx, legend_y, f"{pal['icon']} ", fg=pal['accent'])
        run(grid, lx + 2, legend_y, f"{key}  ", fg=MUTED, dim=True)
        lx += 2 + len(key) + 2

    out = serialize_html(grid) if fmt == 'html' else serialize(grid)
    return out, dict(nodes=nodes, columns=columns, width=width,
                     height=total_h, connectors=len(doc['edges']))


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


def html_page(doc, width=151, root_dir=None):
    """A standalone, viewable HTML document of the diagram — the same cell grid
    as the terminal, served so a browser shows exactly what the pane emits."""
    frag, meta = render(doc, width=width, root_dir=root_dir, fmt='html')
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
    of braille connectors, in-card reference chips for back/cross edges, and a half-block evidence panel.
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

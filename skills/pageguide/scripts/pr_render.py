"""Static PR exports inspired by PageGuide's tree/source/annotation workspace."""
import keyword
from pathlib import PurePosixPath
import re
import textwrap


BG = '#090d15'
FG = '#d5dce9'
MUTED = '#8291a9'
ACCENT = '#71b5ff'


def font(size=16):
    from PIL import ImageFont
    try:
        return ImageFont.truetype('DejaVuSansMono.ttf', size)
    except OSError:
        return ImageFont.load_default()


def diff_rows(patch):
    """Keep actual old/new source numbers; metadata never masquerades as source."""
    old = new = None
    rows = []
    for line in patch.splitlines():
        match = re.match(r'@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@', line)
        if match:
            old, new = map(int, match.groups())
            rows.append(('', '', line, 'hunk'))
        elif old is not None and line[:1] in ('+', '-', ' '):
            kind, content = line[0], line[1:]
            rows.append((old if kind != '+' else '', new if kind != '-' else '', content, kind))
            old += kind != '+'
            new += kind != '-'
        else:
            rows.append(('', '', line, 'meta'))
    return rows


def syntax(draw, xy, text, face, default=FG):
    x, y = xy
    # Restrained lexical accents, not a language parser or semantic analysis.
    for token in re.findall(r'#[^\n]*|"[^"\n]*"|\'[^\'\n]*\'|\b\w+\b|[^\w]', text):
        color = ('#8b9bb4' if token.startswith('#') else '#b9d790'
                 if token.startswith(('"', "'")) else '#c5a3ff'
                 if token in keyword.kwlist else '#e8bb7d' if token.isdigit() else default)
        draw.text((x, y), token, font=face, fill=color)
        x += draw.textlength(token, font=face)


def code_images(patch, output, prefix, path=None, changed_paths=None, summary=None,
                focus_quote=None, max_pages=None):
    """Three panes; optionally one focused excerpt rather than an exhaustive diff."""
    from PIL import Image, ImageDraw
    path = path or prefix
    paths = changed_paths or [path]
    source_rows = diff_rows(patch)
    focus_at = None
    if max_pages is not None:
        if max_pages < 1:
            raise ValueError('max_pages must be positive.')
        match = next((i for i, row in enumerate(source_rows) if focus_quote and focus_quote in row[2]), None)
        if match is None:
            match = next((i for i, row in enumerate(source_rows) if row[3] in ('+', '-')), 0)
        left = max(0, match - 8)
        source_rows = source_rows[left:match + 22]
        focus_at = match - left
    rows = []
    wrapped_focus = 0
    for row_index, (old, new, text, kind) in enumerate(source_rows):
        if row_index == focus_at:
            wrapped_focus = len(rows)
        for part_index, part in enumerate(textwrap.wrap(text.expandtabs(4), width=76,
                replace_whitespace=False, drop_whitespace=False) or ['']):
            rows.append((old if part_index == 0 else '', new if part_index == 0 else '', part, kind))
    if max_pages is not None:
        rows = rows[max(0, wrapped_focus - 8):wrapped_focus + 28]
    rows = rows or [('', '', 'No textual diff.', 'meta')]
    result = []
    face, small = font(16), font(14)
    for page, start in enumerate(range(0, len(rows), 36), 1):
        if max_pages is not None and page > max_pages:
            break
        chunk = rows[start:start + 36]
        height = max(640, 164 + len(chunk) * 25)
        image = Image.new('RGB', (1600, height), BG)
        draw = ImageDraw.Draw(image)
        draw.text((22, 18), 'PAGEGUIDE / PR CHANGE WORKSPACE', font=font(19), fill=FG)
        draw.text((22, 50), (f'FOCUSED EXCERPT / full diff linked  |  source numbers: old / new' if max_pages else f'STATIC EXPORT  |  source numbers: old / new  |  page {page}'), font=small, fill=MUTED)
        draw.text((22, 80), textwrap.shorten(path, width=145, placeholder='...'), font=face, fill=ACCENT)
        for x in (260, 1180):
            draw.line((x, 115, x, height - 20), fill='#293449', width=1)
        draw.text((22, 119), 'CHANGED FILES', font=small, fill=MUTED)
        # Center the directory drawer on the active file, retaining a bounded viewport.
        tree, seen = [], set()
        for name in sorted(paths):
            parts = PurePosixPath(name).parts
            for depth in range(len(parts)):
                entry = '/'.join(parts[:depth + 1])
                if entry not in seen:
                    tree.append((entry, '  ' * min(depth, 4) + parts[depth]
                                 + ('/' if depth < len(parts) - 1 else '')))
                    seen.add(entry)
        active = next((i for i, entry in enumerate(tree) if entry[0] == path), 0)
        first = max(0, active - 8)
        limit = (height - 180) // 24
        for index, (name, label) in enumerate(tree[first:first + limit]):
            y = 153 + index * 24
            if name == path:
                draw.rounded_rectangle((12, y - 2, 249, y + 21), radius=3, fill='#1c304b')
            label = label if len(label) <= 26 else label[:23] + '...'
            draw.text((22, y), label, font=small, fill=ACCENT if name == path else MUTED)
        if first or len(tree) > first + limit:
            draw.text((22, height - 35), 'Tree viewport / current file', font=small, fill=MUTED)
        draw.text((279, 119), 'OLD   NEW   SOURCE / DIFF', font=small, fill=MUTED)
        draw.text((1200, 119), 'ANNOTATIONS', font=small, fill=MUTED)
        selected = next((i for i, row in enumerate(chunk) if focus_quote and focus_quote[:48] in row[2]), None)
        if selected is None:
            selected = next((i for i, row in enumerate(chunk) if row[3] in ('+', '-')), 0)
        for index, (old, new, text, kind) in enumerate(chunk):
            y = 153 + index * 25
            if kind in ('+', '-'):
                draw.rectangle((273, y - 1, 1160, y + 23), fill='#142b29' if kind == '+' else '#30212b')
                draw.line((273, y - 1, 273, y + 23), fill='#80d5a8' if kind == '+' else '#f09aab', width=3)
            draw.text((281, y), f'{str(old):>4} {str(new):>4}', font=small, fill=MUTED)
            marker = kind if kind in ('+', '-') else ' '
            draw.text((371, y), marker, font=face, fill='#80d5a8' if kind == '+' else '#f09aab')
            if kind in ('meta', 'hunk'):
                draw.text((392, y), text, font=face, fill=ACCENT if kind == 'hunk' else MUTED)
            else:
                syntax(draw, (392, y), text, face)
        added = sum(1 for row in chunk if row[3] == '+' and row[1] != '')
        removed = sum(1 for row in chunk if row[3] == '-' and row[0] != '')
        box_y = min(max(151, 153 + selected * 25 - 8), height - 285)
        draw.rounded_rectangle((1200, box_y, 1578, box_y + 252), radius=8, outline=ACCENT, width=2)
        draw.text((1216, box_y + 15), f'FILE NOTE / PAGE {page:02}' if summary else f'CHANGE {page:02} / SOURCE EVIDENCE', font=small, fill=ACCENT)
        note = summary or f'This page contains {added} added and {removed} removed source lines. Green marks additions; red marks removals. Numbers identify the original and updated source locations.'
        lines = textwrap.wrap(note, width=36)[:8]
        for index, line in enumerate(lines):
            draw.text((1216, box_y + 48 + index * 22), line, font=face, fill=FG)
        draw.text((1216, box_y + 224), 'CODE ONLY / not a runtime test', font=small, fill=MUTED)
        target_y = 164 + selected * 25
        draw.line((1200, box_y + 32, 1184, box_y + 32, 1184, target_y, 1152, target_y), fill=ACCENT, width=2)
        draw.polygon([(1148, target_y), (1160, target_y - 5), (1160, target_y + 5)], fill=ACCENT)
        name = f'{prefix}-{page}.png'
        image.save(output / name)
        result.append(name)
    return result


def ansi_image(ansi, output):
    """Export the existing truecolor terminal diagram, preserving its cell colors."""
    from PIL import Image, ImageDraw
    ansi = re.sub(r'\x1b\]8;[^\x1b\x07]*(?:\x07|\x1b\\)', '', ansi)
    lines = ansi.splitlines()
    plain = [re.sub(r'\x1b\[[0-9;]*m', '', line) for line in lines]
    width = max(map(len, plain), default=1)
    if width * max(1, len(lines)) > 300000:
        raise ValueError('Diagram too large for a single PR image; reduce the workspace scope.')
    image = Image.new('RGB', (width * 10 + 32, len(lines) * 22 + 48), '#0c0c0f')
    draw = ImageDraw.Draw(image)
    face = font(16)
    for row, line in enumerate(lines):
        fg, bg, column = '#c9c9d4', '#0c0c0f', 0
        for token in re.split(r'(\x1b\[[0-9;]*m)', line):
            if token.startswith('\x1b['):
                values = [int(v or 0) for v in token[2:-1].split(';')]
                i = 0
                while i < len(values):
                    if values[i] == 0:
                        fg, bg = '#c9c9d4', '#0c0c0f'
                    elif values[i] in (38, 48) and values[i + 1:i + 2] == [2] and i + 4 < len(values):
                        color = tuple(values[i + 2:i + 5])
                        if values[i] == 38:
                            fg = color
                        else:
                            bg = color
                        i += 4
                    i += 1
            else:
                for char in token:
                    x, y = 16 + column * 10, 24 + row * 22
                    draw.rectangle((x, y, x + 9, y + 21), fill=bg)
                    draw.text((x, y), char, font=face, fill=fg)
                    column += 1
    image.save(output)

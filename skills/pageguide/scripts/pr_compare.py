"""Explicit before/after architecture and app UI evidence; no inferred runtime proof."""
import hashlib
import textwrap


def diagram_delta(before, after):
    old, new = before['nodes'], after['nodes']
    edges = lambda visual: {(e['from'], e['to'], e['label']) for e in visual['edges']}
    return dict(added=sorted(new.keys() - old.keys()), removed=sorted(old.keys() - new.keys()),
                changed=sorted(key for key in old.keys() & new.keys() if old[key] != new[key]),
                added_edges=sorted(edges(after) - edges(before)),
                removed_edges=sorted(edges(before) - edges(after)))


def diagram_comparison(before, after, output, name):
    from PIL import Image, ImageDraw
    from pr_render import font
    delta = diagram_delta(before, after)
    panels = []
    for visual, heading, marks, color in ((before, 'BEFORE / MERGE BASE', delta['removed'], '#fb7185'),
                                          (after, 'AFTER / HEAD', delta['added'], '#4ade80')):
        with Image.open(output / visual['image']) as source:
            panel = source.convert('RGB')
        draw = ImageDraw.Draw(panel)
        for key in marks + delta['changed']:
            x, y, w, h = visual['node_regions'][key]
            draw.rounded_rectangle((x - 6, y - 6, x + w + 6, y + h + 6), radius=6,
                                   outline=color if key in marks else '#fbbf24', width=5)
            badge = ('+ ADDED' if visual is after else '- REMOVED') if key in marks else 'CHANGED'
            draw.text((x + 4, max(0, y - 24)), badge, font=font(18), fill=color)
        panel.thumbnail((1080, 1400), Image.Resampling.LANCZOS)
        panels.append((panel, heading))
    height = 210 + max(p.height for p, _ in panels)
    canvas = Image.new('RGB', (2240, height), '#0f172a')
    draw = ImageDraw.Draw(canvas)
    draw.text((25, 15), 'ARCHITECTURE CHANGE / SOURCE-BACKED BEFORE -> AFTER', font=font(26), fill='#e2e8f0')
    summary = ('Added: ' + (', '.join(after['nodes'][key]['label'] for key in delta['added']) or 'none')
               + ' | Removed: ' + (', '.join(before['nodes'][key]['label'] for key in delta['removed']) or 'none')
               + f' | Added relationships: {len(delta["added_edges"])}')
    for index, line in enumerate(textwrap.wrap(summary, width=140)[:3]):
        draw.text((25, 55 + index * 24), line, font=font(20), fill='#4ade80')
    for index, (panel, heading) in enumerate(panels):
        x = 20 + index * 1120
        draw.text((x, 140), heading, font=font(23), fill='#fbbf24' if index == 0 else '#4ade80')
        canvas.paste(panel, (x, 185))
    target = output / (name + '.png')
    canvas.save(target)
    return dict(image=target.name, status='authored-graph-delta', delta=delta,
                sha256=hashlib.sha256(target.read_bytes()).hexdigest())


def ui_comparison(before, after, output, name):
    from pr_callout import pdf_comparison
    # The shared focused renderer only arranges supplied captures; it does not
    # claim these were captured automatically or that the application passed tests.
    before = dict(before, quote=before['ui_label'], pdf_sha256=before['source_sha256'])
    after = dict(after, quote=after['ui_label'], pdf_sha256=after['source_sha256'])
    result = pdf_comparison(before, after, output, name,
                            subject='APP / WEBSITE UI', compare_images=True)
    result['provenance'] = 'Explicit before/after captures supplied by caller; not independent runtime verification.'
    return result

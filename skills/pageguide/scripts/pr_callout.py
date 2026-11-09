"""Pillow export of the shared web-callout layout and big-arrow-inspired styling."""
import hashlib
import textwrap


def labeled_callout(image, region, label):
    """Draw an outlined orange sign and bent arrow, keeping the target readable."""
    from PIL import ImageDraw
    from pr_render import font
    from web_callout import layout_callout

    x, y, width, height = region
    layout = layout_callout(dict(x=x, y=y, width=width, height=height),
                            dict(width=image.width, height=image.height), label,
                            dict(color='orange', shape='bend', style='arrow', size='L'))
    draw = ImageDraw.Draw(image)
    appearance = layout['appearance']
    color, contrast, scale = appearance['color'], appearance['contrast'], layout['scale']
    # Same double-stroked target, curve, arrowhead, and sign as web_callout.svg_callout.
    box = (x - 5, y - 5, x + width + 5, y + height + 5)
    for stroke, thickness in ((contrast, 9), (color, 4)):
        draw.rounded_rectangle(box, radius=12, outline=stroke, width=round(thickness))
    sx, sy = layout['start']
    tx, ty = layout['tip']
    dx, dy = layout['direction']
    ex, ey = tx - dx * 22 * scale, ty - dy * 22 * scale
    if dx:
        middle = (sx + ex) / 2
        bend = 24 * scale if sy + 24 * scale < image.height - 12 else -24 * scale
        controls = ((middle, sy + bend), (middle, ey + bend))
    else:
        middle = (sy + ey) / 2
        bend = 24 * scale if sx + 24 * scale < image.width - 12 else -24 * scale
        controls = ((sx + bend, middle), (ex + bend, middle))
    points = []
    for i in range(65):
        t, u = i / 64, 1 - i / 64
        points.append((u**3 * sx + 3 * u*u*t * controls[0][0] + 3 * u*t*t * controls[1][0] + t**3 * ex,
                       u**3 * sy + 3 * u*u*t * controls[0][1] + 3 * u*t*t * controls[1][1] + t**3 * ey))
    for stroke, thickness in ((contrast, 16), (color, 10)):
        draw.line(points, fill=stroke, width=round(thickness * scale), joint='curve')
    ax, ay = tx - dx * 27 * scale, ty - dy * 27 * scale
    px, py = -dy, dx
    triangle = [(tx, ty), (ax + px * 16 * scale, ay + py * 16 * scale),
                (ax - px * 16 * scale, ay - py * 16 * scale)]
    draw.polygon(triangle, fill=color)
    draw.line(triangle + [triangle[0]], fill=contrast, width=3, joint='curve')
    b = layout['label_box']
    draw.rounded_rectangle((b['x'], b['y'], b['x'] + b['width'], b['y'] + b['height']),
                           radius=round(14 * scale), fill=color, outline=contrast, width=3)
    for i, line in enumerate(layout['lines']):
        draw.text((b['x'] + 16 * scale, b['y'] + 10 * scale + i * layout['line_height']),
                  line, font=font(round(layout['font'])), fill=contrast)
    return layout


def pdf_panel(marked, original, region, version, quote, output, name, label=None, subject='SELECTED PDF PASSAGE'):
    """Preserve full pages, with explicit version chrome and a readable labelled arrow."""
    from PIL import Image, ImageDraw
    from pr_render import font
    phase = 'BEFORE' if version == 'base' else 'AFTER'
    title = f'{phase} / {subject}'
    with Image.open(marked) as source:
        image = source.convert('RGB')
    layout = labeled_callout(image, region, label or f'{phase}: {quote}')
    header = 118
    canvas = Image.new('RGB', (image.width, image.height + header), '#0f172a')
    canvas.paste(image, (0, header))
    draw = ImageDraw.Draw(canvas)
    draw.text((24, 16), title, font=font(28), fill='#fbbf24' if version == 'base' else '#86efac')
    lines = textwrap.wrap(quote, width=max(12, int((image.width - 48) / 12)))
    for i, line in enumerate(lines[:2]):
        draw.text((24, 56 + i * 23), line, font=font(19), fill='#e2e8f0')
    target = output / (name + '.png')
    canvas.save(target)
    # Original toggle retains the identical header and untouched page geometry.
    with Image.open(original) as source:
        plain = source.convert('RGB')
    canvas.paste(plain, (0, header))
    untouched = output / (name + '-original.png')
    canvas.save(untouched)
    return dict(image=target.name, original=untouched.name,
                sha256=hashlib.sha256(target.read_bytes()).hexdigest(),
                phase=phase, callout_label=layout['label'],
                callout=dict(style='outlined-labelled-bend', color=layout['appearance']['color'],
                             target=layout['target'], label_box=layout['label_box'],
                             tip=layout['tip'], page_offset_y=header))


def pdf_comparison(before, after, output, name, subject='SELECTED TEXT', compare_images=False):
    """Focus on the checked passages and labels, not two nearly identical full pages."""
    from PIL import Image, ImageDraw
    from pr_render import font
    same_quote = before['quote'] == after['quote']
    same_image = before['pdf_sha256'] == after['pdf_sha256']
    status = ('identical-captures' if same_image else 'different-captures') if compare_images else (
        'same-selected-quote' if same_quote else 'different-selected-quotes')
    title = (subject + ': BEFORE -> AFTER') if compare_images or not same_quote else 'NO SELECTED TEXT CHANGE'
    canvas = Image.new('RGB', (1680, 800), '#0f172a')
    draw = ImageDraw.Draw(canvas)
    draw.text((28, 20), title, font=font(30), fill='#e2e8f0')
    draw.text((28, 65), 'Caller-supplied UI captures / not independent test verification' if compare_images else
              'Quote-checked passages / focused crops / not an automatic semantic PDF diff',
              font=font(19), fill='#94a3b8')
    for index, visual in enumerate((before, after)):
        left = 24 + index * 832
        color = '#fbbf24' if index == 0 else '#86efac'
        draw.rounded_rectangle((left, 115, left + 806, 740), radius=12, outline=color, width=3)
        draw.text((left + 22, 135), visual['phase'], font=font(34), fill=color)
        for line_index, line in enumerate(textwrap.wrap(visual['quote'], width=45)[:3]):
            draw.text((left + 22, 190 + 28 * line_index), line, font=font(25), fill='#e2e8f0')
        callout = visual['callout']
        target, label = callout['target'], callout['label_box']
        offset = callout['page_offset_y']
        with Image.open(output / visual['image']) as source:
            x0 = max(0, int(min(target['x'], label['x']) - 35))
            y0 = max(offset, int(min(target['y'], label['y']) - 35 + offset))
            x1 = min(source.width, int(max(target['x'] + target['width'], label['x'] + label['width']) + 35))
            y1 = min(source.height, int(max(target['y'] + target['height'], label['y'] + label['height']) + 35 + offset))
            crop = source.crop((x0, y0, x1, y1)).convert('RGB')
        crop.thumbnail((762, 380), Image.Resampling.LANCZOS)
        canvas.paste(crop, (left + (806 - crop.width) // 2, 315))
    draw.text((28, 763), ('Captures are identical.' if same_image else 'Capture pixels differ; inspect the labelled target.')
              if compare_images else ('Same selected quote: inspect other page content separately.' if same_quote else
              'The two selected quotes differ. Full original pages are retained separately.'),
              font=font(20), fill='#94a3b8')
    target = output / (name + '.png')
    canvas.save(target)
    return dict(image=target.name, status=status, before_quote=before['quote'], after_quote=after['quote'],
                same_pdf=before['pdf_sha256'] == after['pdf_sha256'],
                sha256=hashlib.sha256(target.read_bytes()).hexdigest())

"""Draw a labelled arrow to a real Playwright element during evidence capture."""
from pathlib import Path
import textwrap
import uuid
from xml.etree.ElementTree import Element, SubElement, tostring, fromstring

SVG = 'http://www.w3.org/2000/svg'


def layout_callout(box, viewport, label):
    """Choose free space beside the target; never place the label over it."""
    width, height = viewport['width'], viewport['height']
    if width < 120 or height < 120:
        raise ValueError('Viewport too small for a readable evidence callout.')
    left, top = max(0, box['x']), max(0, box['y'])
    right, bottom = min(width, box['x'] + box['width']), min(height, box['y'] + box['height'])
    if right <= left or bottom <= top: raise ValueError('Evidence target is outside the viewport.')
    target = dict(x=left, y=top, width=right-left, height=bottom-top)
    label = ' '.join(label.split())[:100] or 'Evidence'
    label_width = min(width - 24, 440, max(200, len(label) * 11 + 32))
    lines = textwrap.wrap(label, max(8, int((label_width - 32) / 12)))
    label_height = 24 + len(lines) * 27
    cx, cy = (left + right) / 2, (top + bottom) / 2
    candidates = [
        ('above', top - label_height - 65, dict(x=max(12, min(width-label_width-12, cx-label_width/2)), y=top-label_height-65)),
        ('below', height-bottom-label_height-65, dict(x=max(12, min(width-label_width-12, cx-label_width/2)), y=bottom+65)),
        ('left', left-label_width-65, dict(x=left-label_width-65, y=max(12, min(height-label_height-12, cy-label_height/2)))),
        ('right', width-right-label_width-65, dict(x=right+65, y=max(12, min(height-label_height-12, cy-label_height/2))))
    ]
    viable = [(side, space, pos) for side, space, pos in candidates if space >= 12]
    if not viable:
        # A huge text block may occupy the entire viewport. Do not fabricate an
        # arrow to a different target or cover its text with a floating label.
        raise ValueError('No free space beside this target for an evidence callout.')
    side, _, position = max(viable, key=lambda candidate: candidate[1])
    label_box = dict(position, width=label_width, height=label_height)
    if side == 'above': start, tip, direction = (position['x']+label_width/2, position['y']+label_height), (cx, top-8), (0,1)
    elif side == 'below': start, tip, direction = (position['x']+label_width/2, position['y']), (cx,bottom+8), (0,-1)
    elif side == 'left': start, tip, direction = (position['x']+label_width,position['y']+label_height/2), (left-8,cy), (1,0)
    else: start, tip, direction = (position['x'],position['y']+label_height/2), (right+8,cy), (-1,0)
    return dict(label=label, lines=lines, target=target, label_box=label_box, side=side,
                start=start, tip=tip, direction=direction, viewport=viewport)


def svg_callout(layout):
    """User labels are escaped as text, never interpreted as markup."""
    width, height = layout['viewport']['width'], layout['viewport']['height']
    svg = Element('svg', xmlns=SVG, width=str(width), height=str(height), viewBox=f'0 0 {width} {height}')
    def node(name, **attrs): return SubElement(svg, name, {k.replace('_','-'):str(v) for k,v in attrs.items()})
    color = '#5b4fd5'
    b = layout['target']
    for stroke, stroke_width in [('white',10),(color,5)]:
        node('rect', x=b['x']-5,y=b['y']-5,width=b['width']+10,height=b['height']+10,rx=10,fill='none',stroke=stroke,stroke_width=stroke_width)
    sx,sy=layout['start']; tx,ty=layout['tip']; dx,dy=layout['direction']
    # End the shaft inside the arrowhead; the tip itself stops before the target.
    ex,ey=tx-dx*24,ty-dy*24
    if dx:
        middle=(sx+ex)/2; path=f'M {sx} {sy} C {middle} {sy}, {middle} {ey}, {ex} {ey}'
    else:
        middle=(sy+ey)/2; path=f'M {sx} {sy} C {sx} {middle}, {ex} {middle}, {ex} {ey}'
    for stroke, stroke_width in [('white',20),(color,13)]:
        node('path',d=path,fill='none',stroke=stroke,stroke_width=stroke_width,stroke_linecap='round')
    ax,ay=tx-dx*29,ty-dy*29; px,py=-dy,dx
    points=f'{tx},{ty} {ax+px*18},{ay+py*18} {ax-px*18},{ay-py*18}'
    node('polygon',points=points,fill=color,stroke='white',stroke_width=3,stroke_linejoin='round')
    b=layout['label_box']
    node('rect',x=b['x']+2,y=b['y']+5,width=b['width'],height=b['height'],rx=16,fill='#000000',opacity='.25')
    node('rect',x=b['x'],y=b['y'],width=b['width'],height=b['height'],rx=16,fill=color,stroke='white',stroke_width=3)
    text=node('text',x=b['x']+16,y=b['y']+31,fill='white',font_family='Arial, sans-serif',font_size=23,font_weight=700)
    for i,line in enumerate(layout['lines']):
        SubElement(text,'tspan',x=str(b['x']+16),dy='0' if i==0 else '27').text=line
    return tostring(svg,encoding='unicode')


def capture_callout(page, path, target, label):
    """Keep original pixels, then add a temporary, noninteractive SVG overlay."""
    path=Path(path)
    original=path.with_name(path.stem+'.original.png')
    target.scroll_into_view_if_needed()
    page.screenshot(path=str(original),timeout=10000,animations='disabled')
    box=target.bounding_box()
    if not box: raise ValueError('Evidence target has no visible bounding box.')
    viewport=page.evaluate('({width: innerWidth, height: innerHeight})')
    layout=layout_callout(box,viewport,label)
    identifier='pageguide-callout-'+uuid.uuid4().hex
    def describe(node):
        return dict(tag=node.tag.rsplit('}',1)[-1], attrs=node.attrib,
                    text=node.text or '', children=[describe(child) for child in node])
    graphic=describe(fromstring(svg_callout(layout)))
    host=None
    try:
        host=page.evaluate_handle('''({graphic, id}) => {
            const host=document.createElement('div'); host.id=id;
            host.setAttribute('data-pageguide-callout', '');
            host.style.cssText='all:initial!important;position:fixed!important;inset:0!important;width:100vw!important;height:100vh!important;z-index:2147483647!important;pointer-events:none!important;display:block!important;opacity:1!important;visibility:visible!important';
            const build = spec => {
                const node=document.createElementNS('http://www.w3.org/2000/svg',spec.tag);
                for (const [key,value] of Object.entries(spec.attrs)) node.setAttribute(key,value);
                node.textContent=spec.text;
                for (const child of spec.children) node.appendChild(build(child));
                return node;
            };
            const shadow=host.attachShadow({mode:'open'}); shadow.appendChild(build(graphic));
            document.documentElement.appendChild(host); return host;
        }''',dict(graphic=graphic,id=identifier))
        page.screenshot(path=str(path),timeout=10000,animations='disabled')
    finally:
        if host is not None:
            try: host.evaluate('node => node.remove()')
            finally: host.dispose()
    return dict(original=str(original), annotation=layout)

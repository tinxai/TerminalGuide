"""Draw a labelled arrow to a real Playwright element during evidence capture."""
from pathlib import Path
import math
import re
import textwrap
import uuid
from xml.etree.ElementTree import Element, SubElement, tostring, fromstring

SVG = 'http://www.w3.org/2000/svg'


# Styling is inspired by big-arrow-on-the-screen; rendering remains page-local SVG.
COLORS = dict(red='#ff3b30', orange='#ff9500', yellow='#ffcc00', green='#20b34b',
              teal='#00afa5', blue='#008cff', purple='#9945ff', pink='#e54b96',
              black='#202020', white='#ffffff')
AUTO_COLORS = ('blue','orange','green','purple','teal','red','pink')


def normalize_style(options=None, index=0):
    if options is not None and not isinstance(options,dict):
        raise ValueError('callout_style must be an object.')
    options = dict(options or {})
    unknown = set(options)-{'color','shape','style','size','corners'}
    if unknown:
        raise ValueError('Unknown callout style options: '+', '.join(sorted(unknown)))
    color = options.get('color','auto')
    if color=='auto': color=AUTO_COLORS[index%len(AUTO_COLORS)]
    if not isinstance(color,str) or (color not in COLORS and not re.fullmatch(r'#[0-9a-fA-F]{6}',color)):
        raise ValueError('Callout color must be auto, a named color, or #RRGGBB.')
    result=dict(color=COLORS.get(color,color),shape=options.get('shape','bend'),
                style=options.get('style','arrow'),size=options.get('size','M'),
                corners=options.get('corners','round'))
    for key,choices in dict(shape=('bend','straight','zigzag'),style=('arrow','ring','box'),
                            size=('S','M','L'),corners=('round','sharp')).items():
        if result[key] not in choices:
            raise ValueError(f'Invalid callout {key}: {result[key]}')
    # Choose the higher-contrast text/border for the actual fill color.
    rgb=[int(result['color'][i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
    luminance=sum(v*w for v,w in zip(linear,(.2126,.7152,.0722)))
    result['contrast']='#111111' if (luminance+.05)/.05 >= 1.05/(luminance+.05) else '#ffffff'
    return result


def layout_callout(box, viewport, label, options=None):
    """Choose free space beside the target; never place the label over it."""
    appearance=normalize_style(options)
    scale={'S':.8,'M':1,'L':1.2}[appearance['size']]
    width, height = viewport['width'], viewport['height']
    if width < 120 or height < 120:
        raise ValueError('Viewport too small for a readable evidence callout.')
    left, top = max(0, box['x']), max(0, box['y'])
    right, bottom = min(width, box['x'] + box['width']), min(height, box['y'] + box['height'])
    if right <= left or bottom <= top: raise ValueError('Evidence target is outside the viewport.')
    target = dict(x=left, y=top, width=right-left, height=bottom-top)
    label = ' '.join(label.split())[:100] or 'Evidence'
    font=20*scale
    line_height=25*scale
    label_width = min(width-24,440*scale,max(170*scale,len(label)*font*.6+32*scale))
    lines = textwrap.wrap(label,max(8,int((label_width-32*scale)/(font*.6))))
    label_height = 24*scale+len(lines)*line_height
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
                start=start, tip=tip, direction=direction, viewport=viewport,
                appearance=appearance,scale=scale,font=font,line_height=line_height)


def svg_callout(layout):
    """User labels are escaped as text, never interpreted as markup."""
    width, height = layout['viewport']['width'], layout['viewport']['height']
    svg = Element('svg', xmlns=SVG, width=str(width), height=str(height), viewBox=f'0 0 {width} {height}')
    def node(name, **attrs): return SubElement(svg, name, {k.replace('_','-'):str(v) for k,v in attrs.items()})
    appearance=layout.get('appearance') or normalize_style()
    color,contrast=appearance['color'],appearance['contrast']
    scale=layout.get('scale',1)
    radius=14*scale if appearance['corners']=='round' else 0
    b=layout['target']
    # Ring and box styles terminate in an outline, leaving target pixels visible.
    for stroke,stroke_width in [(contrast,9),(color,4)]:
        if appearance['style']=='ring':
            node('ellipse',cx=b['x']+b['width']/2,cy=b['y']+b['height']/2,
                 rx=b['width']/2+5,ry=b['height']/2+5,fill='none',stroke=stroke,stroke_width=stroke_width)
        else:
            node('rect',x=b['x']-5,y=b['y']-5,width=b['width']+10,height=b['height']+10,
                 rx=3 if appearance['style']=='box' else 10,fill='none',stroke=stroke,stroke_width=stroke_width)
    sx,sy=layout['start'];tx,ty=layout['tip'];dx,dy=layout['direction']
    head=appearance['style']=='arrow'
    if appearance['shape']=='straight':
        length=math.hypot(tx-sx,ty-sy)
        dx,dy=(tx-sx)/length,(ty-sy)/length
    ex,ey=(tx-dx*22*scale,ty-dy*22*scale) if head else (tx,ty)
    if appearance['shape']=='straight':
        path=f'M {sx} {sy} L {ex} {ey}'
    elif appearance['shape']=='zigzag':
        vx,vy=ex-sx,ey-sy
        length=max(1,math.hypot(vx,vy));px,py=-vy/length,vx/length
        points=[(sx,sy)]+[(sx+vx*t+px*offset*scale,sy+vy*t+py*offset*scale)
                         for t,offset in ((.3,10),(.5,-10),(.7,10))]+[(ex,ey)]
        path='M '+' L '.join(f'{x} {y}' for x,y in points)
    elif dx:
        middle=(sx+ex)/2
        bend=24*scale if sy+24*scale<height-12 else -24*scale
        path=f'M {sx} {sy} C {middle} {sy+bend}, {middle} {ey+bend}, {ex} {ey}'
    else:
        middle=(sy+ey)/2
        bend=24*scale if sx+24*scale<width-12 else -24*scale
        path=f'M {sx} {sy} C {sx+bend} {middle}, {ex+bend} {middle}, {ex} {ey}'
    for stroke,stroke_width in [(contrast,16),(color,10)]:
        node('path',d=path,fill='none',stroke=stroke,stroke_width=stroke_width*scale,
             stroke_linecap='round',stroke_linejoin='round')
    if head:
        ax,ay=tx-dx*27*scale,ty-dy*27*scale;px,py=-dy,dx
        points=f'{tx},{ty} {ax+px*16*scale},{ay+py*16*scale} {ax-px*16*scale},{ay-py*16*scale}'
        node('polygon',points=points,fill=color,stroke=contrast,stroke_width=3,stroke_linejoin='round')
    b=layout['label_box']
    node('rect',x=b['x']+2,y=b['y']+4,width=b['width'],height=b['height'],rx=radius,fill='#000000',opacity='.2')
    node('rect',x=b['x'],y=b['y'],width=b['width'],height=b['height'],rx=radius,fill=color,stroke=contrast,stroke_width=3)
    text=node('text',x=b['x']+16*scale,y=b['y']+29*scale,fill=contrast,font_family='Arial, sans-serif',
              font_size=layout.get('font',20),font_weight=700)
    for i,line in enumerate(layout['lines']):
        SubElement(text,'tspan',x=str(b['x']+16*scale),dy='0' if i==0 else str(layout.get('line_height',25))).text=line
    return tostring(svg,encoding='unicode')


class RegionTarget:
    """A rectangle chosen from a screenshot, for content with no page element: a canvas map,
    a chart drawn in a canvas, a picture of a table. It answers the two calls a callout needs."""

    def __init__(self, page, region, within=None, unit='fraction'):
        if unit not in ('fraction', 'px'):
            raise ValueError('unit must be fraction or px.')
        if not isinstance(region, dict) or set(region) != {'x', 'y', 'width', 'height'}:
            raise ValueError('region needs exactly x, y, width and height.')
        values = {}
        for key, value in region.items():
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError('region values must be numbers.')
            values[key] = float(value)
        if values['width'] <= 0 or values['height'] <= 0 or values['x'] < 0 or values['y'] < 0:
            raise ValueError('region needs a positive size and a position that is not negative.')
        if unit == 'fraction' and (values['x'] + values['width'] > 1.0001 or values['y'] + values['height'] > 1.0001):
            raise ValueError('A fraction region must stay inside 0 to 1.')
        self.page, self.values, self.within, self.unit = page, values, within, unit

    def scroll_into_view_if_needed(self):
        if self.within is not None:
            self.within.scroll_into_view_if_needed()

    def bounding_box(self):
        base = self.within.bounding_box() if self.within is not None else \
            self.page.evaluate('({x: 0, y: 0, width: innerWidth, height: innerHeight})')
        if not base:
            return None
        v, across, down = self.values, 1, 1
        if self.unit == 'fraction':
            across, down = base['width'], base['height']
        return dict(x=base['x'] + v['x'] * across, y=base['y'] + v['y'] * down,
                    width=v['width'] * across, height=v['height'] * down)


def capture_callout(page, path, target, label, options=None):
    """Keep original pixels, then add a temporary, noninteractive SVG overlay."""
    path=Path(path)
    original=path.with_name(path.stem+'.original.png')
    target.scroll_into_view_if_needed()
    page.screenshot(path=str(original),timeout=10000,animations='disabled')
    box=target.bounding_box()
    if not box: raise ValueError('Evidence target has no visible bounding box.')
    viewport=page.evaluate('({width: innerWidth, height: innerHeight})')
    layout=layout_callout(box,viewport,label,options)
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

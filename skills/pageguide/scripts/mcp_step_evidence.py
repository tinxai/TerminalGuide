"""Ordered text and focused screenshot evidence for MCP application steps."""
import base64
import copy
from datetime import datetime, timezone
import hashlib
import struct
import zlib
from pathlib import Path

from evidence_image import read_screenshot
from herdr_integration import save_snapshot
from png_viewport import PNGViewport


def step_document(application, index, label, action, observation):
    lines = [
        f'Step\t{index}',
        f'Application\t{application}',
        f'Action\t{action}',
        f'Observed\t{observation}',
        f'Captured\t{datetime.now(timezone.utc).isoformat()}',
    ]
    source = '\n'.join(lines) + '\n'
    annotation = dict(start_line=3, end_line=4, label=f'Step {index}: {label}',
                      note=observation, quote=lines[2], kind='evidence')
    return dict(title=f'{application} — step {index}: {label}', path='-', source=source,
                lines=lines, annotations=[annotation], glossary=[],
                sha256=hashlib.sha256(source.encode()).hexdigest())


def normalized_region(screenshot, region):
    """Convert x/y/width/height fractions into bounded source pixel coordinates."""
    image = read_screenshot(screenshot)
    width, height = image['width'], image['height']
    if region is None:
        return image, None
    if len(region) != 4 or any(not isinstance(value, (int, float)) for value in region):
        raise ValueError('Step screenshot region must contain four numeric fractions.')
    x = max(0, min(width - 1, round(region[0] * width)))
    y = max(0, min(height - 1, round(region[1] * height)))
    w = max(1, min(width - x, round(region[2] * width)))
    h = max(1, min(height - y, round(region[3] * height)))
    return image, dict(x=x, y=y, width=w, height=h, source_sha256=image['sha256'])


def png_chunk(kind, payload):
    return (struct.pack('!I', len(payload)) + kind + payload
            + struct.pack('!I', zlib.crc32(kind + payload) & 0xffffffff))


def highlight_region(data, region, rgb=(255, 64, 160)):
    """Draw a high-contrast rectangle around the exact step target."""
    viewport = PNGViewport(data)
    viewport.decode()
    if viewport.color not in (2, 6):
        raise ValueError('Step highlighting requires an RGB or RGBA screenshot.')
    pixels = bytearray(viewport.pixels)
    channels = viewport.channels
    thickness = max(3, min(8, min(region['width'], region['height']) // 12))
    x0, y0 = region['x'], region['y']
    x1, y1 = x0 + region['width'] - 1, y0 + region['height'] - 1
    def paint(x, y):
        offset = (y * viewport.width + x) * channels
        pixels[offset:offset + 3] = bytes(rgb)
        if channels == 4:
            pixels[offset + 3] = 255
    for band in range(thickness):
        for x in range(x0, x1 + 1):
            paint(x, min(y1, y0 + band)); paint(x, max(y0, y1 - band))
        for y in range(y0, y1 + 1):
            paint(min(x1, x0 + band), y); paint(max(x0, x1 - band), y)
    stride = viewport.width * channels
    rows = [b'\0' + bytes(pixels[y * stride:(y + 1) * stride]) for y in range(viewport.height)]
    header = struct.pack('!II', viewport.width, viewport.height) + data[24:29]
    return (data[:8] + png_chunk(b'IHDR', header) + viewport.palette
            + png_chunk(b'IDAT', zlib.compress(b''.join(rows))) + png_chunk(b'IEND', b''))


def save_step(application, index, step_id, label, action, observation,
              screenshot=None, region=None):
    """Save one normal text citation and an optional focused visual citation."""
    doc = step_document(application, index, label, action, observation)
    text = save_snapshot(doc)
    visual = []
    pixel_region = None
    if screenshot:
        visual_doc = copy.deepcopy(doc)
        image, pixel_region = normalized_region(screenshot, region)
        visual_doc['screenshot'] = image
        if pixel_region:
            original_data = base64.b64decode(image['png_base64'])
            annotated_data = highlight_region(original_data, pixel_region)
            annotated_hash = hashlib.sha256(annotated_data).hexdigest()
            visual_doc['original_screenshot'] = image
            visual_doc['screenshot'] = dict(mime='image/png', width=image['width'],
                                            height=image['height'], sha256=annotated_hash,
                                            png_base64=base64.b64encode(annotated_data).decode('ascii'))
            pixel_region['source_sha256'] = annotated_hash
            pixel_region['source_variant'] = 'annotated'
            crop = PNGViewport(annotated_data).crop(pixel_region['x'], pixel_region['y'],
                                                    pixel_region['width'], pixel_region['height'])
            visual_doc['evidence_region'] = pixel_region
            visual_doc['detail_screenshot'] = dict(
                mime='image/png', width=pixel_region['width'], height=pixel_region['height'],
                sha256=hashlib.sha256(crop).hexdigest(),
                png_base64=base64.b64encode(crop).decode('ascii'))
        visual = save_snapshot(visual_doc)
    return dict(index=index, id=step_id, label=label, action=action,
                observation=observation, text_evidence=text,
                screenshot_evidence=visual, region=pixel_region)


def capture_steps(application, specifications, screenshot=None):
    """Persist an ordered, inspectable sequence for one completed MCP tool call."""
    steps = []
    for index, spec in enumerate(specifications, 1):
        steps.append(save_step(application, index, spec['id'], spec['label'],
                               spec['action'], spec['observation'],
                               screenshot=screenshot if spec.get('screenshot') else None,
                               region=spec.get('region')))
    return steps

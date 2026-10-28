"""Ordered text and focused screenshot evidence for MCP application steps."""
import base64
import copy
from datetime import datetime, timezone
import hashlib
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
    annotation = dict(start_line=1, end_line=5, label=f'Step {index}: {label}',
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
            data = base64.b64decode(image['png_base64'])
            crop = PNGViewport(data).crop(pixel_region['x'], pixel_region['y'],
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

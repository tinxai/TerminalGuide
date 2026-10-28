"""Ordered text and focused screenshot evidence for MCP application steps."""
import base64
import copy
from datetime import datetime, timezone
import hashlib
import json
import struct
import zlib
from pathlib import Path

from evidence_image import read_screenshot
from herdr_integration import save_snapshot
from png_viewport import PNGViewport

MIN_CONTEXT_WIDTH = 640
MIN_CONTEXT_HEIGHT = 360
HD_WIDTH = 1280
HD_HEIGHT = 720


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def canonical_hash(value):
    """Hash JSON without depending on dictionary insertion order."""
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True,
                         separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def state_difference(before, after):
    """Return changed state fields while preserving their before/after values."""
    before = before or {}
    after = after or {}
    if not isinstance(before, dict) or not isinstance(after, dict):
        return {} if before == after else {'value': {'before': before, 'after': after}}
    difference = {}
    for key in sorted(set(before) | set(after)):
        old = before.get(key)
        new = after.get(key)
        if old != new:
            difference[key] = {'before': old, 'after': new}
    return difference


def semantic_target(target, application):
    """Normalize an accessible target; coordinates remain an explicit fallback."""
    if target is None:
        return None
    if not isinstance(target, dict):
        raise ValueError('A trajectory target must be a dictionary.')
    result = {key: target.get(key) for key in
              ('role', 'name', 'identifier', 'bounds', 'source') if target.get(key) is not None}
    result['application'] = target.get('application') or application
    if not any(result.get(key) for key in ('role', 'name', 'identifier', 'bounds')):
        raise ValueError('A trajectory target needs a role, name, identifier, or bounds.')
    if result.get('bounds') is not None:
        bounds = result['bounds']
        if (not isinstance(bounds, (list, tuple)) or len(bounds) != 4
                or any(not isinstance(value, (int, float)) for value in bounds)):
            raise ValueError('Target bounds must contain x, y, width, and height.')
        result['bounds'] = list(bounds)
    result.setdefault('source', 'coordinates' if result.get('bounds') is not None
                      and not any(result.get(key) for key in ('role', 'name', 'identifier'))
                      else 'accessibility')
    return result


def validate_manifest(manifest):
    """Reject reordered or modified steps in a saved trajectory manifest."""
    previous = None
    steps = manifest.get('steps') if isinstance(manifest, dict) else None
    if not isinstance(steps, list):
        raise ValueError('A trajectory manifest needs a steps list.')
    for expected_index, step in enumerate(steps, 1):
        if step.get('index') != expected_index:
            raise ValueError('Trajectory step indexes are not contiguous.')
        if step.get('previous_hash') != previous:
            raise ValueError('Trajectory previous-hash link is invalid.')
        expected_hash = canonical_hash({key: value for key, value in step.items()
                                        if key != 'hash'})
        if step.get('hash') != expected_hash:
            raise ValueError(f'Trajectory step {expected_index} hash is invalid.')
        previous = step['hash']
    if manifest.get('head_hash') != previous:
        raise ValueError('Trajectory head hash is invalid.')
    return True


def step_document(application, index, label, action, observation):
    lines = [
        f'Step\t{index}',
        f'Application\t{application}',
        f'Action\t{action}',
        f'Observed\t{observation}',
        f'Captured\t{utc_now()}',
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


def contextual_region(target, image_width, image_height):
    """Expand a small action target into a readable crop with surrounding UI."""
    desired_width = min(image_width, max(target['width'] * 5, MIN_CONTEXT_WIDTH))
    desired_height = min(image_height, max(target['height'] * 4, MIN_CONTEXT_HEIGHT))
    center_x = target['x'] + target['width'] / 2
    center_y = target['y'] + target['height'] / 2
    x = max(0, min(image_width - desired_width, round(center_x - desired_width / 2)))
    y = max(0, min(image_height - desired_height, round(center_y - desired_height / 2)))
    return dict(x=x, y=y, width=desired_width, height=desired_height)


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
    context_region = None
    source_resolution = None
    if screenshot:
        visual_doc = copy.deepcopy(doc)
        image, pixel_region = normalized_region(screenshot, region)
        source_resolution = {'width': image['width'], 'height': image['height'],
                             'high_definition': (image['width'] >= HD_WIDTH
                                                 and image['height'] >= HD_HEIGHT)}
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
            context_region = contextual_region(pixel_region, image['width'], image['height'])
            context_region['source_sha256'] = annotated_hash
            context_region['source_variant'] = 'annotated'
            crop = PNGViewport(annotated_data).crop(context_region['x'], context_region['y'],
                                                    context_region['width'], context_region['height'])
            visual_doc['target_region'] = pixel_region
            visual_doc['evidence_region'] = context_region
            visual_doc['source_resolution'] = source_resolution
            visual_doc['detail_screenshot'] = dict(
                mime='image/png', width=context_region['width'], height=context_region['height'],
                sha256=hashlib.sha256(crop).hexdigest(),
                png_base64=base64.b64encode(crop).decode('ascii'))
        visual = save_snapshot(visual_doc)
    return dict(index=index, id=step_id, label=label, action=action,
                observation=observation, text_evidence=text,
                screenshot_evidence=visual, region=pixel_region,
                context_region=context_region, source_resolution=source_resolution)


def evidence_view(steps, mode='completion'):
    """Select after-state evidence for completion or action/result pairs for a guide."""
    if mode not in ('completion', 'guide'):
        raise ValueError('Evidence mode must be completion or guide.')
    if mode == 'completion':
        completed = [step for step in steps if step.get('verified') is True
                     and step.get('status', 'completed') == 'completed']
        if not completed:
            return {'mode': mode, 'steps': []}
        step = completed[-1]
        return {'mode': mode, 'steps': [{
            'id': step['id'], 'label': step['label'],
            'after_screenshot_evidence': step.get('after_screenshot_evidence', []),
            'verification': step.get('verification'),
        }]}
    return {'mode': mode, 'steps': [{
        'id': step['id'], 'label': step['label'], 'target': step.get('target'),
        'action_screenshot_evidence': step.get('action_screenshot_evidence', []),
        'after_screenshot_evidence': step.get('after_screenshot_evidence', []),
        'action_context_region': step.get('action_context_region'),
        'action_source_resolution': step.get('action_source_resolution'),
        'verification': step.get('verification'),
    } for step in steps]}


class ActionTrajectory:
    """Capture evidence at the moment each adapter action runs."""
    def __init__(self, application, capture, task=None, state_capture=None,
                 text_capture=None, progress=None):
        self.application = application
        self.capture = capture
        self.task = task
        self.state_capture = state_capture or (lambda: {})
        self.text_capture = text_capture or (lambda: [])
        self.progress = progress
        self.steps = []

    def _finish(self, step):
        previous = self.steps[-1]['hash'] if self.steps else None
        step['previous_hash'] = previous
        step['hash'] = canonical_hash({key: value for key, value in step.items()
                                       if key != 'hash'})
        self.steps.append(step)
        if self.progress:
            self.progress(dict(type='trajectory.step', index=step['index'],
                               id=step['id'], label=step['label'],
                               status=step['status'], verified=step['verified']))
        return step

    def manifest(self):
        """Return a portable, hash-linked record of all captured actions."""
        return dict(version=1, task=self.task, application=self.application,
                    created_at=self.steps[0]['timestamp'] if self.steps else utc_now(),
                    head_hash=self.steps[-1]['hash'] if self.steps else None,
                    steps=copy.deepcopy(self.steps))

    def evidence(self, mode='completion'):
        """Return citations ordered for a completion answer or teaching guide."""
        return evidence_view(self.steps, mode)

    def write_manifest(self, path):
        """Atomically persist the trajectory manifest."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name('.' + path.name + '.tmp')
        temporary.write_text(json.dumps(self.manifest(), ensure_ascii=False,
                                        indent=2) + '\n', encoding='utf-8')
        temporary.replace(path)
        return path

    def observe(self, step_id, label, action, observation, region, target=None,
                parent_step=None):
        """Record a state reached outside this adapter, such as MCP connection."""
        screenshot = self.capture()
        saved = save_step(self.application, len(self.steps) + 1, step_id, label,
                          action, observation, screenshot=screenshot, region=region)
        saved['phase'] = 'observed'
        saved['status'] = 'completed'
        saved['verified'] = True
        saved['verification'] = {'passed': True, 'message': observation}
        saved['timestamp'] = utc_now()
        saved['parent_step'] = parent_step
        saved['target'] = semantic_target(target, self.application)
        saved['before'] = {}
        saved['after'] = {'state': self.state_capture(), 'text': self.text_capture()}
        saved['state_difference'] = {}
        saved['before_screenshot_evidence'] = []
        saved['action_screenshot_evidence'] = saved['screenshot_evidence']
        saved['action_context_region'] = saved.get('context_region')
        saved['action_source_resolution'] = saved.get('source_resolution')
        saved['after_screenshot_evidence'] = saved['screenshot_evidence']
        return self._finish(saved)

    def perform(self, step_id, label, action, perform, before_observation,
                after_observation, before_region, after_region=None, verify=None,
                target=None, parent_step=None, state_capture=None, text_capture=None):
        """Capture before, execute one action, capture after, then verify it."""
        index = len(self.steps) + 1
        capture_state = state_capture or self.state_capture
        capture_text = text_capture or self.text_capture
        timestamp = utc_now()
        before_image = self.capture()
        before_state = capture_state()
        before_text = capture_text()
        before = save_step(self.application, index, step_id + '-before',
                           label + ' — before', 'Prepare to ' + action,
                           before_observation, screenshot=before_image,
                           region=before_region)
        error = None
        outcome = None
        try:
            outcome = perform()
        except Exception as exc:
            error = exc
        # Capture the resulting UI before verification can perform more reads or waits.
        after_image = self.capture()
        after_state = capture_state()
        after_text = capture_text()
        verified = error is None
        if verified and verify is not None:
            try:
                verified = bool(verify(outcome))
            except Exception as exc:
                error = exc
                verified = False
        after = save_step(self.application, index, step_id, label, action,
                          after_observation, screenshot=after_image,
                          region=after_region or before_region)
        step = dict(after, phase='completed' if verified else 'failed',
                    status='completed' if verified else 'failed', verified=verified,
                    verification={'passed': verified,
                                  'message': after_observation if verified else
                                  (str(error) if error else 'Verification returned false.')},
                    outcome=outcome, timestamp=timestamp, parent_step=parent_step,
                    target=semantic_target(target, self.application),
                    before={'state': before_state, 'text': before_text},
                    after={'state': after_state, 'text': after_text},
                    state_difference=state_difference(before_state, after_state),
                    before_text_evidence=before['text_evidence'],
                    before_screenshot_evidence=before['screenshot_evidence'],
                    action_screenshot_evidence=before['screenshot_evidence'],
                    action_context_region=before.get('context_region'),
                    action_source_resolution=before.get('source_resolution'),
                    after_screenshot_evidence=after['screenshot_evidence'])
        step['screenshot_evidence'] = (before['screenshot_evidence']
                                       + after['screenshot_evidence'])
        self._finish(step)
        if error is not None:
            raise error
        if not verified:
            raise ValueError(f'MCP adapter verification failed after: {action}')
        return step


def capture_steps(application, specifications, screenshot=None):
    """Persist an ordered, inspectable sequence for one completed MCP tool call."""
    steps = []
    for index, spec in enumerate(specifications, 1):
        steps.append(save_step(application, index, spec['id'], spec['label'],
                               spec['action'], spec['observation'],
                               screenshot=screenshot if spec.get('screenshot') else None,
                               region=spec.get('region')))
    return steps

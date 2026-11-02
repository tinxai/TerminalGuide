"""Ordered text and focused screenshot evidence for MCP application steps."""
import base64
import copy
from datetime import datetime, timezone
import hashlib
import json
import math
import shutil
import struct
import subprocess
import time
import zlib
from pathlib import Path

from evidence_image import read_screenshot
from herdr_integration import save_snapshot
from png_viewport import PNGViewport

MIN_CONTEXT_WIDTH = 640
MIN_CONTEXT_HEIGHT = 360
HD_WIDTH = 1280
HD_HEIGHT = 720
GUIDE_PATHS = ('manual', 'auto')
ACTION_ACTORS = ('human', 'agent')
SAFETY_LEVELS = ('read_only', 'reversible', 'user_required', 'irreversible', 'unspecified')


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def safety_record(level='unspecified', reason=None):
    """Normalize the safety declaration carried by every guide step.

    The level is advisory only: it is shown in the arrow and evidence so the
    user can decide. The guide never gates, pauses, or blocks on it.
    """
    if level not in SAFETY_LEVELS:
        raise ValueError('Safety level must be read_only, reversible, user_required, irreversible, or unspecified.')
    return {'level': level, 'reason': reason}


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
              ('role', 'name', 'identifier', 'window', 'document', 'bounds',
               'screen_bounds', 'coordinate_space', 'source')
              if target.get(key) is not None}
    result['application'] = target.get('application') or application
    if not any(result.get(key) for key in
               ('role', 'name', 'identifier', 'bounds', 'screen_bounds')):
        raise ValueError('A trajectory target needs a role, name, identifier, or bounds.')
    for key in ('bounds', 'screen_bounds'):
        if result.get(key) is not None:
            bounds = result[key]
            if (not isinstance(bounds, (list, tuple)) or len(bounds) != 4
                    or any(not isinstance(value, (int, float)) for value in bounds)):
                raise ValueError(f'Target {key} must contain x, y, width, and height.')
            result[key] = list(bounds)
    if result.get('screen_bounds') is not None:
        result['coordinate_space'] = 'screen-top-left'
    result.setdefault('source', 'coordinates' if (result.get('bounds') is not None
                                                   or result.get('screen_bounds') is not None)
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


def highlight_region(data, region, rgb=(255, 159, 10)):
    """Draw a high-contrast target outline and a large arrow toward it."""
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
        if not (0 <= x < viewport.width and 0 <= y < viewport.height):
            return
        offset = (y * viewport.width + x) * channels
        pixels[offset:offset + 3] = bytes(rgb)
        if channels == 4:
            pixels[offset + 3] = 255
    def disk(x, y, radius):
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                if dx * dx + dy * dy <= radius * radius:
                    paint(x + dx, y + dy)
    def line(start, end, radius):
        x0_line, y0_line = start
        x1_line, y1_line = end
        distance = max(abs(x1_line - x0_line), abs(y1_line - y0_line), 1)
        for index in range(distance + 1):
            ratio = index / distance
            disk(round(x0_line + (x1_line - x0_line) * ratio),
                 round(y0_line + (y1_line - y0_line) * ratio), radius)
    for band in range(thickness):
        for x in range(x0, x1 + 1):
            paint(x, min(y1, y0 + band)); paint(x, max(y0, y1 - band))
        for y in range(y0, y1 + 1):
            paint(min(x1, x0 + band), y); paint(max(x0, x1 - band), y)
    spaces = {'left': x0, 'right': viewport.width - 1 - x1,
              'top': y0, 'bottom': viewport.height - 1 - y1}
    side = max(spaces, key=spaces.get)
    available = spaces[side]
    if available >= max(8, thickness * 2):
        center_x, center_y = (x0 + x1) // 2, (y0 + y1) // 2
        gap = thickness + 2
        if side == 'left':
            end = (max(0, x0 - gap), center_y); start = (max(0, end[0] - available * 3 // 4), center_y)
        elif side == 'right':
            end = (min(viewport.width - 1, x1 + gap), center_y)
            start = (min(viewport.width - 1, end[0] + available * 3 // 4), center_y)
        elif side == 'top':
            end = (center_x, max(0, y0 - gap)); start = (center_x, max(0, end[1] - available * 3 // 4))
        else:
            end = (center_x, min(viewport.height - 1, y1 + gap))
            start = (center_x, min(viewport.height - 1, end[1] + available * 3 // 4))
        arrow_radius = max(2, thickness // 2)
        line(start, end, arrow_radius)
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = max(math.hypot(dx, dy), 1)
        ux, uy = dx / length, dy / length
        head = max(8, thickness * 3)
        wing = max(5, thickness * 2)
        base_x, base_y = end[0] - ux * head, end[1] - uy * head
        left = (round(base_x - uy * wing), round(base_y + ux * wing))
        right = (round(base_x + uy * wing), round(base_y - ux * wing))
        line(left, end, arrow_radius); line(right, end, arrow_radius)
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


def _bound_region(region, width, height):
    """Clamp an x/y/width/height pixel region to lie inside a width x height image."""
    x = max(0, min(width - 1, int(round(region['x']))))
    y = max(0, min(height - 1, int(round(region['y']))))
    return dict(x=x, y=y,
                width=max(1, min(width - x, int(round(region['width'])))),
                height=max(1, min(height - y, int(round(region['height'])))))


def save_overlay_step(application, index, step_id, label, action, observation,
                      screenshot, target_region, overlay_region):
    """Save a step whose highlight is the real on-screen overlay already in the pixels.

    `screenshot` is a capture that already contains the live arrow/box/callout;
    `overlay_region` and `target_region` are that overlay's and the control's
    bounds in the capture, in pixels. No synthetic highlight is drawn, so the
    saved evidence uses the exact same wording and colour the user saw. Only the
    overlay crop is stored, so the citation payload stays small and loads fast.
    """
    doc = step_document(application, index, label, action, observation)
    text = save_snapshot(doc)
    image = read_screenshot(screenshot)
    width, height = image['width'], image['height']
    data = base64.b64decode(image['png_base64'])
    overlay = _bound_region(overlay_region, width, height)
    # Keep only the overlay crop as the stored image, so the citation is small.
    base = PNGViewport(data).crop(overlay['x'], overlay['y'], overlay['width'], overlay['height'])
    base_hash = hashlib.sha256(base).hexdigest()
    shot = dict(mime='image/png', width=overlay['width'], height=overlay['height'],
                sha256=base_hash, png_base64=base64.b64encode(base).decode('ascii'))
    # The detail crop must be exactly PNGViewport(screenshot).crop(evidence_region).
    detail = PNGViewport(base).crop(0, 0, overlay['width'], overlay['height'])
    detail_shot = dict(mime='image/png', width=overlay['width'], height=overlay['height'],
                       sha256=hashlib.sha256(detail).hexdigest(),
                       png_base64=base64.b64encode(detail).decode('ascii'))
    target = _bound_region(target_region, width, height)
    target_relative = dict(x=max(0, target['x'] - overlay['x']),
                           y=max(0, target['y'] - overlay['y']),
                           width=target['width'], height=target['height'],
                           source_sha256=base_hash, source_variant='annotated')
    evidence_region = dict(x=0, y=0, width=overlay['width'], height=overlay['height'],
                           source_sha256=base_hash, source_variant='annotated')
    source_resolution = {'width': overlay['width'], 'height': overlay['height'],
                         'high_definition': (overlay['width'] >= HD_WIDTH
                                             and overlay['height'] >= HD_HEIGHT)}
    visual_doc = copy.deepcopy(doc)
    visual_doc['screenshot'] = shot
    visual_doc['original_screenshot'] = shot
    visual_doc['target_region'] = target_relative
    visual_doc['evidence_region'] = evidence_region
    visual_doc['source_resolution'] = source_resolution
    visual_doc['detail_screenshot'] = detail_shot
    visual = save_snapshot(visual_doc)
    return dict(index=index, id=step_id, label=label, action=action,
                observation=observation, text_evidence=text,
                screenshot_evidence=visual, region=target_relative,
                context_region=evidence_region, source_resolution=source_resolution)


def guide_step(step):
    """Project one trajectory record into the terminal guide contract."""
    return {
        'id': step['id'], 'label': step['label'], 'status': step.get('status'),
        'action': step.get('action'), 'observation': step.get('observation'),
        'actor': step.get('actor', 'agent'),
        'requires_user_confirmation': step.get('requires_user_confirmation', False),
        'target': step.get('target'), 'result_target': step.get('result_target'),
        'action_screenshot_evidence': step.get('action_screenshot_evidence', []),
        'after_screenshot_evidence': step.get('after_screenshot_evidence', []),
        'action_context_region': step.get('action_context_region'),
        'action_source_resolution': step.get('action_source_resolution'),
        'verification': step.get('verification'), 'parent_step': step.get('parent_step'),
        'safety': step.get('safety', safety_record()),
        'checkpoint': step.get('checkpoint', False),
    }


def evidence_view(steps, mode='completion', guide_path=None):
    """Select the final proof, or the ordered steps the guide points an arrow at.

    Guide mode never pauses or gates. In the manual path the big arrow points at
    each target in turn and the user decides whether to click it; in the auto
    path the agent performs each step. Both simply return the ordered steps.
    """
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
    guide_path = guide_path or 'manual'
    if guide_path not in GUIDE_PATHS:
        raise ValueError('Guide path must be manual or auto.')
    projected = [guide_step(step) for step in steps]
    if guide_path == 'manual':
        return {'mode': mode, 'guide_path': guide_path,
                'delivery': 'live-arrows', 'execution': 'point-and-decide',
                'steps': projected, 'paused': False}
    return {'mode': mode, 'guide_path': guide_path,
            'execution': 'agent-performed', 'steps': projected, 'paused': False}


def screen_bounds(target):
    """Return global top-left logical points suitable for bigarrow, if available."""
    if not target:
        return None
    if target.get('screen_bounds') is not None:
        return target['screen_bounds']
    if target.get('coordinate_space') in ('screen', 'screen-top-left'):
        return target.get('bounds')
    return None


def bigarrow_command(step, purpose='action', executable='bigarrow', duration=8):
    """Build a non-clicking live-screen overlay from the same verified evidence step."""
    if purpose not in ('action', 'confirmation'):
        raise ValueError('Overlay purpose must be action or confirmation.')
    target = step.get('target') if purpose == 'action' else (step.get('result_target')
                                                             or step.get('target'))
    bounds = screen_bounds(target)
    if bounds is None:
        raise ValueError('A live arrow requires global screen bounds, not screenshot fractions.')
    x, y, width, height = bounds
    rect = ','.join(str(round(value, 2)) for value in (x, y, width, height))
    text = step.get('action') if purpose == 'action' else step.get('observation')
    text = text or step.get('label') or 'PageGuide evidence'
    color = 'orange' if purpose == 'action' else 'green'
    return [executable, 'start', '--rect', rect, '--text', text,
            '--style', 'box', '--color', color, '--duration', str(duration)]


def show_bigarrow(step, purpose='action', executable='bigarrow', duration=8, runner=None):
    """Show an optional bigarrow overlay; PageGuide evidence remains the source of truth."""
    if runner is None and shutil.which(executable) is None:
        raise ValueError(f'{executable} is not installed; terminal evidence is still available.')
    command = bigarrow_command(step, purpose=purpose, executable=executable,
                               duration=duration)
    run = runner or subprocess.run
    result = run(command, check=True, capture_output=True, text=True)
    return {'status': 'shown', 'purpose': purpose, 'command': command,
            'stdout': getattr(result, 'stdout', '')}


def bigarrow_role(role):
    """Translate common Accessibility role spellings to bigarrow's role filter."""
    if not role:
        return None
    compact = ''.join(character for character in role.lower() if character.isalnum())
    if compact.startswith('ax'):
        compact = compact[2:]
    aliases = {'radiobutton': 'radiobutton', 'menubutton': 'menubutton',
               'popupbutton': 'popUpButton', 'textfield': 'textfield'}
    return aliases.get(compact, compact)


def bigarrow_application(target):
    """Select one app window/document when several files are open."""
    application = target.get('application')
    window = target.get('window') or target.get('document')
    if application and window and ':' not in application:
        return f'{application}:{window}'
    return application


def live_bigarrow_command(step, executable='bigarrow', duration=300):
    """Build a foreground arrow that exits only after the indicated target is clicked."""
    target = step.get('target') or {}
    name = target.get('name')
    application = bigarrow_application(target)
    semantic = (name and application and target.get('source') not in
                ('coordinates', 'checked-coordinates'))
    command = [executable, 'point']
    if semantic:
        command += ['--element', name, '--app', application]
        role = bigarrow_role(target.get('role'))
        if role:
            command += ['--role', role]
        command.append('--follow')
    else:
        bounds = screen_bounds(target)
        if bounds is None:
            raise ValueError('A live guide step needs an accessible element or global screen bounds.')
        rect = ','.join(str(round(value, 2)) for value in bounds)
        command += ['--rect', rect]
        if application:
            command += ['--app', application]
    text = step.get('action') or step.get('label') or 'Click the highlighted control.'
    command += ['--text', text, '--color', 'orange', '--shape', 'bend',
                '--until-click', '--duration', str(duration), '--no-animation', '--json']
    return command


def completion_bigarrow_command(steps, executable='bigarrow', duration=300):
    """Build the dismissible green Done overlay shown after a complete live guide."""
    if not steps:
        raise ValueError('A completion notification requires at least one guide step.')
    target = steps[-1].get('target') or {}
    application = bigarrow_application(target)
    command = [executable, 'point']
    if application:
        command += ['--window', application, '--anchor', 'center']
    else:
        bounds = screen_bounds(target)
        if bounds is None:
            raise ValueError('A completion notification needs an application or screen bounds.')
        command += ['--rect', ','.join(str(round(value, 2)) for value in bounds)]
    command += ['--text', 'Done', '--color', 'green', '--style', 'box',
                '--close-button', '--duration', str(duration), '--no-animation', '--json']
    return command


def run_live_arrow_guide(steps, executable='bigarrow', duration=300, runner=None,
                         clock=None, on_step=None):
    """Watch target clicks and hand off immediately to the next on-screen arrow."""
    if runner is None and shutil.which(executable) is None:
        raise ValueError(f'{executable} is not installed; install bigarrow 0.5.1 or newer.')
    commands = [live_bigarrow_command(step, executable=executable, duration=duration)
                for step in steps]
    run = runner or subprocess.run
    now = clock or time.monotonic
    events = []
    previous_end = None
    for index, (step, command) in enumerate(zip(steps, commands), 1):
        started = now()
        transition_ms = None if previous_end is None else round((started - previous_end) * 1000, 2)
        result = run(command, check=False, capture_output=True, text=True)
        ended = now()
        stdout = getattr(result, 'stdout', '') or ''
        payload = None
        for line in reversed(stdout.splitlines()):
            try:
                payload = json.loads(line)
                break
            except json.JSONDecodeError:
                continue
        returncode = getattr(result, 'returncode', 0)
        if returncode != 0:
            stderr = getattr(result, 'stderr', '') or ''
            raise RuntimeError(f'bigarrow step {index} failed: {stderr.strip() or returncode}')
        reason = (payload or {}).get('dismissedReason')
        event = {'index': index, 'id': step.get('id'), 'label': step.get('label'),
                 'status': 'clicked' if reason == 'clicked' else 'interrupted',
                 'dismissed_reason': reason, 'shown_for_seconds': round(ended - started, 3),
                 'transition_ms': transition_ms, 'command': command}
        events.append(event)
        if on_step:
            on_step(dict(event))
        if reason != 'clicked':
            return {'status': 'interrupted', 'completed': False, 'events': events,
                    'stopped_at': index}
        previous_end = ended
    transitions = [event['transition_ms'] for event in events
                   if event['transition_ms'] is not None]
    done_command = completion_bigarrow_command(steps, executable=executable, duration=duration)
    done_result = run(done_command, check=False, capture_output=True, text=True)
    done_returncode = getattr(done_result, 'returncode', 0)
    done_stdout = getattr(done_result, 'stdout', '') or ''
    done_payload = None
    for line in reversed(done_stdout.splitlines()):
        try:
            done_payload = json.loads(line)
            break
        except json.JSONDecodeError:
            continue
    notification = {
        'status': 'dismissed' if done_returncode == 0 else 'failed',
        'text': 'Done',
        'dismissed_reason': (done_payload or {}).get('dismissedReason'),
        'command': done_command,
    }
    return {'status': 'completed', 'completed': True, 'events': events,
            'max_transition_ms': max(transitions) if transitions else 0,
            'completion_notification': notification}


class ActionTrajectory:
    """Capture evidence at the moment each adapter action runs."""
    def __init__(self, application, capture, task=None, state_capture=None,
                 text_capture=None, progress=None, guide_path='auto'):
        if guide_path not in GUIDE_PATHS:
            raise ValueError('Guide path must be manual or auto.')
        self.application = application
        self.capture = capture
        self.task = task
        self.state_capture = state_capture or (lambda: {})
        self.text_capture = text_capture or (lambda: [])
        self.progress = progress
        self.guide_path = guide_path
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
        return dict(version=2, task=self.task, application=self.application,
                    guide_path=self.guide_path,
                    created_at=self.steps[0]['timestamp'] if self.steps else utc_now(),
                    head_hash=self.steps[-1]['hash'] if self.steps else None,
                    steps=copy.deepcopy(self.steps))

    def evidence(self, mode='completion', guide_path=None):
        """Return final proof or a manual/automatic guide presentation."""
        return evidence_view(self.steps, mode, guide_path=guide_path or self.guide_path)

    def live_arrows(self, steps=None, executable='bigarrow', duration=300,
                    runner=None, clock=None, on_step=None):
        """Run an on-screen click-to-advance arrow sequence for guide steps."""
        selected = steps if steps is not None else [step for step in self.steps
                                                    if step.get('target')]
        return run_live_arrow_guide(selected, executable=executable, duration=duration,
                                    runner=runner, clock=clock, on_step=on_step)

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
        saved['result_target'] = saved['target']
        saved['actor'] = 'agent'
        saved['requires_user_confirmation'] = False
        saved['safety'] = safety_record('read_only', reason='Observation only; no application mutation.')
        saved['checkpoint'] = False
        saved['before'] = {}
        saved['after'] = {'state': self.state_capture(), 'text': self.text_capture()}
        saved['state_difference'] = {}
        saved['before_screenshot_evidence'] = []
        saved['action_screenshot_evidence'] = saved['screenshot_evidence']
        saved['action_context_region'] = saved.get('context_region')
        saved['action_source_resolution'] = saved.get('source_resolution')
        saved['after_screenshot_evidence'] = saved['screenshot_evidence']
        return self._finish(saved)

    def observe_overlay(self, step_id, label, action, observation, target_region,
                        overlay_region, target=None, parent_step=None):
        """Record a step whose highlight is the real on-screen bigarrow overlay.

        `capture()` must return a screenshot that already shows the overlay;
        `overlay_region`/`target_region` are its and the control's pixel bounds.
        The saved evidence keeps the exact wording and colour the user saw and
        stores only the overlay crop, so it loads fast.
        """
        screenshot = self.capture()
        saved = save_overlay_step(self.application, len(self.steps) + 1, step_id, label,
                                  action, observation, screenshot, target_region, overlay_region)
        saved['phase'] = 'observed'
        saved['status'] = 'completed'
        saved['verified'] = True
        saved['verification'] = {'passed': True, 'message': observation}
        saved['timestamp'] = utc_now()
        saved['parent_step'] = parent_step
        saved['target'] = semantic_target(target, self.application)
        saved['result_target'] = saved['target']
        saved['actor'] = 'agent'
        saved['requires_user_confirmation'] = False
        saved['safety'] = safety_record('read_only', reason='Overlay observation; no mutation.')
        saved['checkpoint'] = False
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
                target=None, parent_step=None, state_capture=None, text_capture=None,
                actor='agent', result_target=None, safety='unspecified',
                safety_reason=None):
        """Capture the before-state, execute the action, then capture and verify.

        The guide never gates: `safety` is recorded for the evidence only.
        """
        if actor not in ACTION_ACTORS:
            raise ValueError('Action actor must be human or agent.')
        if safety not in SAFETY_LEVELS:
            raise ValueError('Unknown action safety level.')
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
                    actor=actor, requires_user_confirmation=False,
                    safety=safety_record(safety, reason=safety_reason), checkpoint=False,
                    target=semantic_target(target, self.application),
                    result_target=semantic_target(result_target, self.application),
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

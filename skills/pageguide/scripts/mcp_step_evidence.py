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
USER_WAIT_STATUSES = ('awaiting_user', 'awaiting_confirmation')
SAFETY_LEVELS = ('read_only', 'reversible', 'user_required', 'irreversible', 'unspecified')
BUNDLE_SAFE_LEVELS = ('read_only', 'reversible')


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def safety_record(level='unspecified', reason=None, restoration=None):
    """Normalize the safety declaration carried by every guide step."""
    if level not in SAFETY_LEVELS:
        raise ValueError('Safety level must be read_only, reversible, user_required, irreversible, or unspecified.')
    return {'level': level, 'bundle_safe': level in BUNDLE_SAFE_LEVELS,
            'reason': reason, 'restoration': restoration}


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
    """Select final proof, a manual next-step queue, or an automatic action history."""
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
    resolved_requests = {step.get('parent_step') for step in steps
                         if step.get('verified') is True and step.get('parent_step')}
    waiting = [step for step in projected if step.get('status') in USER_WAIT_STATUSES
               and step.get('id') not in resolved_requests]
    if guide_path == 'manual':
        safe_steps = [step for step in projected
                      if step.get('status') == 'completed'
                      and (step.get('safety', {}).get('bundle_safe')
                           or (step.get('actor') == 'human'
                               and step.get('verification', {}).get('passed') is True))]
        checkpoint = waiting[0] if waiting else None
        return {'mode': mode, 'guide_path': guide_path,
                'delivery': 'bundle', 'execution': 'checkpointed-bundle',
                'steps': projected, 'bundle_steps': safe_steps,
                'checkpoint': checkpoint, 'next_action': checkpoint,
                'paused': bool(waiting),
                'bundle_ready': bool(safe_steps or checkpoint)}
    confirmations = [step for step in waiting
                     if step.get('status') == 'awaiting_confirmation'
                     or step.get('requires_user_confirmation')]
    return {'mode': mode, 'guide_path': guide_path,
            'execution': 'agent-with-confirmation-gates', 'steps': projected,
            'confirmation_requests': confirmations,
            'paused': bool(confirmations)}


def bundle_manifest(steps, title='PageGuide manual walkthrough'):
    """Build one collection plan for safe completed steps plus the next checkpoint."""
    view = evidence_view(steps, 'guide', 'manual')
    selected = list(view['bundle_steps'])
    if view.get('checkpoint'):
        selected.append(view['checkpoint'])
    items = []
    answer = []
    seen = set()
    for index, step in enumerate(selected, 1):
        pairs = [('action', step.get('action_screenshot_evidence', []))]
        if step.get('status') == 'completed':
            pairs.append(('result', step.get('after_screenshot_evidence', [])))
        refs = []
        for phase, citations in pairs:
            for citation in citations:
                url = citation.get('url') if isinstance(citation, dict) else None
                if not url or url in seen:
                    continue
                seen.add(url)
                item_id = f'step_{index}_{phase}'
                items.append({'id': item_id,
                              'label': f"Step {index}: {step['label']} — {phase}",
                              'citation': url})
                refs.append(item_id)
                break
        if refs:
            if step.get('status') in USER_WAIT_STATUSES:
                text = f"Stop here: {step.get('action') or step['label']}"
            else:
                text = f"Step {index}: {step.get('action') or step['label']}"
            answer.append({'text': text, 'evidence': refs})
    if not items:
        return None
    return {'version': 1, 'title': title, 'answer': answer, 'items': items}


def save_guide_bundle(steps, title='PageGuide manual walkthrough'):
    """Save a checkpointed manual walkthrough as one browsable evidence collection."""
    import tempfile
    from collection_model import build_collection
    manifest = bundle_manifest(steps, title=title)
    if manifest is None:
        return []
    with tempfile.TemporaryDirectory(prefix='pageguide-bundle-') as directory:
        path = Path(directory) / 'collection.json'
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')
        document = build_collection(path)
    return save_snapshot(document)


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
    return {'status': 'completed', 'completed': True, 'events': events,
            'max_transition_ms': max(transitions) if transitions else 0}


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

    def bundle(self, title=None):
        """Return one PageGuide collection for a manual safe-step bundle."""
        if self.guide_path != 'manual':
            raise ValueError('Only manual guide trajectories produce checkpointed bundles.')
        return save_guide_bundle(self.steps, title=title or self.task or
                                 f'{self.application} manual walkthrough')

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

    def request_user_action(self, step_id, label, action, observation, region,
                            target=None, confirmation=False, parent_step=None,
                            safety='user_required', safety_reason=None):
        """Capture the next target and pause without pretending the action occurred."""
        screenshot = self.capture()
        saved = save_step(self.application, len(self.steps) + 1, step_id, label,
                          action, observation, screenshot=screenshot, region=region)
        saved.update(phase='before_action',
                     status='awaiting_confirmation' if confirmation else 'awaiting_user',
                     verified=False,
                     verification={'passed': None, 'message': observation},
                     timestamp=utc_now(), parent_step=parent_step,
                     actor='human', requires_user_confirmation=True,
                     safety=safety_record(safety, reason=safety_reason), checkpoint=True,
                     target=semantic_target(target, self.application), result_target=None,
                     before={'state': self.state_capture(), 'text': self.text_capture()},
                     after=None, state_difference={},
                     before_screenshot_evidence=saved['screenshot_evidence'],
                     action_screenshot_evidence=saved['screenshot_evidence'],
                     action_context_region=saved.get('context_region'),
                     action_source_resolution=saved.get('source_resolution'),
                     screenshot_region=list(region),
                     after_screenshot_evidence=[])
        return self._finish(saved)

    def record_user_result(self, request_id, label, observation, region,
                           verify=None, result_target=None):
        """Append immutable after-state proof for a previously requested human action."""
        request = next((step for step in reversed(self.steps)
                        if step.get('id') == request_id
                        and step.get('status') in USER_WAIT_STATUSES), None)
        if request is None:
            raise ValueError(f'No pending user request named {request_id}.')
        screenshot = self.capture()
        after_state = self.state_capture()
        after_text = self.text_capture()
        verified = True
        error = None
        if verify is not None:
            try:
                verified = bool(verify())
            except Exception as exc:
                error = exc
                verified = False
        saved = save_step(self.application, len(self.steps) + 1,
                          request_id + '-result', label, request['action'], observation,
                          screenshot=screenshot, region=region)
        saved.update(phase='after_action', status='completed' if verified else 'failed',
                     verified=verified,
                     verification={'passed': verified,
                                   'message': observation if verified else
                                   (str(error) if error else 'Verification returned false.')},
                     timestamp=utc_now(), parent_step=request_id, actor='human',
                     requires_user_confirmation=request.get('requires_user_confirmation', False),
                     safety=request.get('safety', safety_record('user_required')),
                     checkpoint=False, target=request.get('target'),
                     result_target=semantic_target(result_target, self.application),
                     before=request.get('before'),
                     after={'state': after_state, 'text': after_text},
                     state_difference=state_difference(
                         (request.get('before') or {}).get('state'), after_state),
                     before_screenshot_evidence=request.get('before_screenshot_evidence', []),
                     action_screenshot_evidence=request.get('action_screenshot_evidence', []),
                     action_context_region=request.get('action_context_region'),
                     action_source_resolution=request.get('action_source_resolution'),
                     after_screenshot_evidence=saved['screenshot_evidence'])
        saved['screenshot_evidence'] = (saved['action_screenshot_evidence']
                                        + saved['after_screenshot_evidence'])
        self._finish(saved)
        if error is not None:
            raise error
        if not verified:
            raise ValueError(f'MCP user-action verification failed after: {request["action"]}')
        return saved

    def perform_allowed_action(self, request_id, perform, after_observation,
                               after_region, verify=None, result_target=None):
        """Perform only the exact pending checkpoint after the user replies allow."""
        request = next((step for step in reversed(self.steps)
                        if step.get('id') == request_id
                        and step.get('status') in USER_WAIT_STATUSES), None)
        if request is None:
            raise ValueError(f'No pending user request named {request_id}.')
        return self.perform(
            request_id + '-allowed', request['label'] + ' — allowed', request['action'],
            perform, request['observation'], after_observation,
            request.get('screenshot_region') or (0, 0, 1, 1), after_region=after_region,
            verify=verify, target=request.get('target'), parent_step=request_id,
            actor='agent', result_target=result_target, safety='user_required',
            safety_reason='The user explicitly allowed this exact checkpoint action.')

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

    def perform(self, step_id, label, action, perform, before_observation,
                after_observation, before_region, after_region=None, verify=None,
                target=None, parent_step=None, state_capture=None, text_capture=None,
                actor='agent', requires_user_confirmation=False, user_confirmed=False,
                result_target=None, safety='unspecified', safety_reason=None,
                bundle=False, rollback=None, verify_rollback=None):
        """Capture, execute and verify; pause first when an automatic step needs consent."""
        if actor not in ACTION_ACTORS:
            raise ValueError('Action actor must be human or agent.')
        if safety not in SAFETY_LEVELS:
            raise ValueError('Unknown action safety level.')
        if bundle and safety not in BUNDLE_SAFE_LEVELS:
            raise ValueError('A manual bundle may execute only read-only or reversible actions.')
        if bundle and safety == 'reversible' and rollback is None:
            raise ValueError('A reversible bundle action requires a rollback function.')
        if requires_user_confirmation and not user_confirmed:
            return self.request_user_action(
                step_id + '-confirmation', 'Confirmation required', action,
                before_observation, before_region, target=target, confirmation=True,
                parent_step=parent_step, safety='user_required',
                safety_reason=safety_reason or 'Explicit user confirmation required.')
        if requires_user_confirmation and user_confirmed and parent_step is None:
            confirmation_id = step_id + '-confirmation'
            if any(step.get('id') == confirmation_id
                   and step.get('status') == 'awaiting_confirmation'
                   for step in self.steps):
                parent_step = confirmation_id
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
        restoration = {'attempted': False, 'passed': None, 'message': None}
        if bundle and safety == 'read_only':
            restoration = {'attempted': False, 'passed': True,
                           'message': 'Declared read-only; no rollback required.'}
        elif bundle and safety == 'reversible':
            restoration['attempted'] = True
            try:
                rollback()
                restored = True if verify_rollback is None else bool(verify_rollback())
                restoration['passed'] = restored
                restoration['message'] = ('Original state restored.' if restored else
                                          'Rollback verification returned false.')
                if not restored:
                    verified = False
                    error = ValueError(restoration['message'])
            except Exception as exc:
                restoration['passed'] = False
                restoration['message'] = str(exc)
                verified = False
                error = exc
        after = save_step(self.application, index, step_id, label, action,
                          after_observation, screenshot=after_image,
                          region=after_region or before_region)
        step = dict(after, phase='completed' if verified else 'failed',
                    status='completed' if verified else 'failed', verified=verified,
                    verification={'passed': verified,
                                  'message': after_observation if verified else
                                  (str(error) if error else 'Verification returned false.')},
                    outcome=outcome, timestamp=timestamp, parent_step=parent_step,
                    actor=actor, requires_user_confirmation=bool(requires_user_confirmation),
                    safety=safety_record(safety, reason=safety_reason,
                                         restoration=restoration), checkpoint=False,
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

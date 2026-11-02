"""Ordered text and focused screenshot evidence for MCP app steps."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import evidence_image
import mcp_step_evidence as steps


def png(width=20, height=10):
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)
    rows = (b'\0' + b'\x30\x80\xd0' * width) * height
    return (evidence_image.SIGNATURE
            + chunk(b'IHDR', struct.pack('!IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))


class MCPStepEvidenceTests(unittest.TestCase):
    def test_capture_steps_keeps_order_and_separate_modalities(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            calls = []
            def save(doc, **kwargs):
                calls.append(doc)
                return [dict(number=1, label=doc['annotations'][0]['label'], url='https://pageguide.invalid/evidence/test/1')]
            with patch.object(steps, 'save_snapshot', side_effect=save):
                result = steps.capture_steps('Demo App', [
                    dict(id='connect', label='Connected', action='Call tool.', observation='Accepted.'),
                    dict(id='button', label='Target button', action='Inspect button.',
                         observation='Button visible.', screenshot=True, region=(0.1, 0.2, 0.5, 0.5)),
                ], screenshot=str(image))
        self.assertEqual([step['id'] for step in result], ['connect', 'button'])
        self.assertEqual(result[0]['screenshot_evidence'], [])
        self.assertTrue(result[1]['screenshot_evidence'])
        self.assertEqual(result[1]['region']['width'], 10)
        self.assertIn('detail_screenshot', calls[-1])
        self.assertIn('original_screenshot', calls[-1])
        self.assertIn('target_region', calls[-1])
        self.assertGreaterEqual(calls[-1]['detail_screenshot']['width'],
                                result[1]['region']['width'])
        self.assertGreaterEqual(calls[-1]['detail_screenshot']['height'],
                                result[1]['region']['height'])
        self.assertEqual(result[1]['context_region']['width'], 20)
        self.assertFalse(result[1]['source_resolution']['high_definition'])
        self.assertNotEqual(calls[-1]['screenshot']['sha256'],
                            calls[-1]['original_screenshot']['sha256'])
        self.assertEqual(calls[-1]['annotations'][0]['start_line'], 3)
        self.assertEqual(calls[-1]['annotations'][0]['end_line'], 4)

    def test_action_trajectory_captures_before_and_after_the_adapter_action(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            events = []
            def capture():
                events.append('capture')
                return str(image)
            def perform():
                events.append('perform')
                return {'visible_rows': ['Pen Set', 'Folder']}
            with patch.object(steps, 'save_snapshot', return_value=[dict(number=1, url='evidence')]):
                trajectory = steps.ActionTrajectory('Numbers', capture)
                recorded = trajectory.perform(
                    'add-filter', 'Add filter', 'Set Units greater than 13.', perform,
                    'The unfiltered table is visible.', 'Only matching rows remain visible.',
                    (0.1, 0.1, 0.5, 0.5), verify=lambda result: result['visible_rows'] == ['Pen Set', 'Folder'])
        self.assertEqual(events, ['capture', 'perform', 'capture'])
        self.assertTrue(recorded['verified'])
        self.assertTrue(recorded['before_screenshot_evidence'])
        self.assertTrue(recorded['after_screenshot_evidence'])
        self.assertEqual(len(recorded['screenshot_evidence']), 2)

    def test_manifest_hash_links_semantic_targets_state_and_progress(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            state = {'filter_panel': False}
            progress = []
            with patch.object(steps, 'save_snapshot', return_value=[]):
                trajectory = steps.ActionTrajectory(
                    'Numbers', lambda: str(image), task='Show rows where Units > 13',
                    state_capture=lambda: dict(state), progress=progress.append)
                first = trajectory.observe(
                    'select-table', 'Selected Toy Sales', 'Select Toy Sales.', 'Selected.',
                    (0.1, 0.1, 0.5, 0.5),
                    target={'role': 'table', 'name': 'Toy Sales'})
                second = trajectory.perform(
                    'open-filter', 'Opened Filter sidebar', 'Open Organize > Filter.',
                    lambda: state.update(filter_panel=True), 'Sidebar closed.', 'Sidebar open.',
                    (0.2, 0.1, 0.3, 0.3), verify=lambda _: state['filter_panel'],
                    target={'role': 'button', 'name': 'Filter', 'identifier': 'filter-button'},
                    parent_step='select-table')
                manifest = trajectory.manifest()
                path = trajectory.write_manifest(Path(temp) / 'trajectory.json')
                self.assertTrue(path.exists())
        self.assertEqual(second['previous_hash'], first['hash'])
        self.assertEqual(manifest['head_hash'], second['hash'])
        self.assertEqual(second['target']['source'], 'accessibility')
        self.assertEqual(second['parent_step'], 'select-table')
        self.assertEqual(second['state_difference']['filter_panel'],
                         {'before': False, 'after': True})
        self.assertEqual([event['status'] for event in progress], ['completed', 'completed'])
        self.assertTrue(steps.validate_manifest(manifest))
        manifest['steps'][0]['label'] = 'Silently changed'
        with self.assertRaisesRegex(ValueError, 'hash is invalid'):
            steps.validate_manifest(manifest)

    def test_failed_verification_is_retained_in_chain(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            with patch.object(steps, 'save_snapshot', return_value=[]):
                trajectory = steps.ActionTrajectory('Numbers', lambda: str(image))
                with self.assertRaisesRegex(ValueError, 'verification failed'):
                    trajectory.perform('filter', 'Filter', 'Enable filter.', lambda: None,
                                       'Disabled.', 'Enabled.', (0, 0, 1, 1),
                                       verify=lambda _: False)
        self.assertEqual(trajectory.steps[0]['status'], 'failed')
        self.assertFalse(trajectory.steps[0]['verification']['passed'])
        self.assertTrue(trajectory.steps[0]['hash'])

    def test_normalized_region_is_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            _, region = steps.normalized_region(str(image), (0.9, 0.8, 0.5, 0.5))
        self.assertEqual(region['width'], 2)
        self.assertEqual(region['height'], 2)

    def test_highlight_region_draws_orange_arrow_outside_target(self):
        data = png(120, 80)
        region = {'x': 90, 'y': 30, 'width': 12, 'height': 12}
        annotated = steps.highlight_region(data, region)
        viewport = steps.PNGViewport(annotated)
        viewport.decode()
        orange = bytes((255, 159, 10))
        outside = 0
        for y in range(viewport.height):
            for x in range(viewport.width):
                offset = (y * viewport.width + x) * viewport.channels
                if bytes(viewport.pixels[offset:offset + 3]) == orange \
                        and not (90 <= x < 102 and 30 <= y < 42):
                    outside += 1
        self.assertGreater(outside, 20)

    def test_contextual_region_keeps_target_and_surrounding_area_visible(self):
        target = {'x': 1000, 'y': 50, 'width': 80, 'height': 40}
        context = steps.contextual_region(target, 1344, 1008)
        self.assertGreaterEqual(context['width'], 640)
        self.assertGreaterEqual(context['height'], 360)
        self.assertLessEqual(context['x'], target['x'])
        self.assertGreaterEqual(context['x'] + context['width'], target['x'] + target['width'])
        self.assertLessEqual(context['y'], target['y'])
        self.assertGreaterEqual(context['y'] + context['height'], target['y'] + target['height'])

    def test_evidence_view_uses_after_state_for_completion_and_pairs_for_guide(self):
        first = {'id': 'click', 'label': 'Click button', 'status': 'completed',
                 'verified': True, 'target': {'role': 'button'},
                 'action_screenshot_evidence': ['action-1'],
                 'after_screenshot_evidence': ['after-1'],
                 'verification': {'passed': True}}
        last = {'id': 'verify', 'label': 'Verify result', 'status': 'completed',
                'verified': True, 'action_screenshot_evidence': ['action-2'],
                'after_screenshot_evidence': ['after-2'],
                'verification': {'passed': True}}
        completion = steps.evidence_view([first, last], 'completion')
        guide = steps.evidence_view([first, last], 'guide')
        self.assertEqual(completion['steps'][0]['after_screenshot_evidence'], ['after-2'])
        self.assertNotIn('action_screenshot_evidence', completion['steps'][0])
        self.assertEqual(guide['steps'][0]['action_screenshot_evidence'], ['action-1'])
        self.assertEqual(guide['steps'][0]['after_screenshot_evidence'], ['after-1'])

    def test_manual_guide_points_at_each_target_without_gating(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            with patch.object(steps, 'save_snapshot', return_value=['evidence']):
                trajectory = steps.ActionTrajectory(
                    'Numbers', lambda: str(image), guide_path='manual')
                trajectory.observe(
                    'open-cell', 'Open the Cell tab', 'Click the Cell tab.',
                    'The Cell tab is highlighted; click it if you want to.',
                    (0.1, 0.1, 0.3, 0.3),
                    target={'role': 'AXRadioButton', 'name': 'Cell'})
                trajectory.observe(
                    'pick-red', 'Pick a red fill', 'Click a red swatch.',
                    'A red swatch is highlighted; click it if you want to.',
                    (0.5, 0.5, 0.2, 0.2),
                    target={'role': 'AXButton', 'name': 'red 51'})
                view = trajectory.evidence('guide', 'manual')
        self.assertFalse(view['paused'])
        self.assertEqual(view['delivery'], 'live-arrows')
        self.assertEqual(view['execution'], 'point-and-decide')
        self.assertEqual([step['id'] for step in view['steps']],
                         ['open-cell', 'pick-red'])
        self.assertEqual(view['steps'][0]['action_screenshot_evidence'], ['evidence'])
        self.assertTrue(steps.validate_manifest(trajectory.manifest()))

    def test_user_required_step_is_shown_not_gated(self):
        # A user_required action is recorded with its safety level for the
        # evidence, but the guide never pauses or waits for confirmation.
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            changed = {'value': False}
            with patch.object(steps, 'save_snapshot', return_value=['evidence']):
                trajectory = steps.ActionTrajectory('Numbers', lambda: str(image),
                                                    guide_path='manual')
                recorded = trajectory.perform(
                    'apply-red', 'Apply red', 'Click a red swatch.',
                    lambda: changed.update(value=True), 'Red swatch highlighted.',
                    'The cell is red.', (0.5, 0.5, 0.2, 0.2),
                    verify=lambda _: changed['value'], safety='user_required',
                    target={'role': 'AXButton', 'name': 'red 51'})
                view = trajectory.evidence('guide', 'manual')
        self.assertTrue(changed['value'])
        self.assertEqual(recorded['safety']['level'], 'user_required')
        self.assertNotIn('bundle_safe', recorded['safety'])
        self.assertFalse(view['paused'])

    def test_overlay_step_stores_only_the_cropped_overlay(self):
        # The screenshot already contains the real bigarrow overlay; save it
        # without a synthetic redraw, cropped to the overlay, so the exact
        # wording/colour is kept and the payload stays small.
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'screen.png'
            image.write_bytes(png(200, 120))
            captured = {}
            def save(doc, **kwargs):
                captured.setdefault('docs', []).append(doc)
                return ['citation']
            with patch.object(steps, 'save_snapshot', side_effect=save):
                saved = steps.save_overlay_step(
                    'App', 1, 'name-event', 'Name the event', 'Click the field.',
                    'Arrow points at the field.', str(image),
                    target_region={'x': 50, 'y': 40, 'width': 30, 'height': 20},
                    overlay_region={'x': 40, 'y': 30, 'width': 100, 'height': 60})
            visual_doc = captured['docs'][-1]
        # the crop must byte-match PNGViewport(screenshot).crop(evidence_region)
        evidence_image.validate_detail_region(visual_doc)
        # screenshot is the crop (100x60), not the full 200x120 image
        self.assertEqual((visual_doc['screenshot']['width'],
                          visual_doc['screenshot']['height']), (100, 60))
        self.assertEqual((visual_doc['detail_screenshot']['width'],
                          visual_doc['detail_screenshot']['height']), (100, 60))
        # target region is relative to the crop origin
        self.assertEqual((visual_doc['target_region']['x'],
                          visual_doc['target_region']['y']), (10, 10))
        self.assertEqual(visual_doc['evidence_region'],
                         {'x': 0, 'y': 0, 'width': 100, 'height': 60,
                          'source_sha256': visual_doc['screenshot']['sha256'],
                          'source_variant': 'annotated'})
        self.assertEqual(saved['screenshot_evidence'], ['citation'])

    def test_overlay_region_is_clamped_to_the_image(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'screen.png'
            image.write_bytes(png(60, 40))
            with patch.object(steps, 'save_snapshot', return_value=['c']) as save:
                steps.save_overlay_step(
                    'App', 1, 's', 'L', 'A', 'O', str(image),
                    target_region={'x': 10, 'y': 5, 'width': 20, 'height': 10},
                    overlay_region={'x': 50, 'y': 30, 'width': 200, 'height': 200})
            doc = save.call_args_list[-1].args[0]
        self.assertLessEqual(doc['screenshot']['width'], 60)
        self.assertLessEqual(doc['screenshot']['height'], 40)

    def test_auto_guide_records_every_completed_action_pair(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            with patch.object(steps, 'save_snapshot', return_value=['citation']):
                trajectory = steps.ActionTrajectory('Shop', lambda: str(image), guide_path='auto')
                trajectory.perform(
                    'add-bananas', 'Add bananas', 'Add two bananas.', lambda: 2,
                    'The banana control is highlighted.', 'Two bananas are in the cart.',
                    (0.1, 0.1, 0.3, 0.3), verify=lambda quantity: quantity == 2,
                    target={'role': 'button', 'name': 'Add bananas'})
                view = trajectory.evidence('guide', 'auto')
        self.assertFalse(view['paused'])
        self.assertEqual(view['execution'], 'agent-performed')
        self.assertEqual(view['steps'][0]['actor'], 'agent')
        self.assertEqual(view['steps'][0]['action_screenshot_evidence'], ['citation'])
        self.assertEqual(view['steps'][0]['after_screenshot_evidence'], ['citation'])

    def test_live_bigarrow_prefers_accessible_elements_and_click_to_advance(self):
        step = {
            'id': 'save', 'label': 'Save', 'action': 'Click Save.',
            'target': {'name': 'Save', 'role': 'AXButton', 'application': 'Numbers',
                       'source': 'accessibility'},
        }
        command = steps.live_bigarrow_command(step)
        self.assertEqual(command[:2], ['bigarrow', 'point'])
        self.assertIn('--element', command)
        self.assertIn('--app', command)
        self.assertIn('--follow', command)
        self.assertIn('--until-click', command)
        self.assertIn('--no-animation', command)
        self.assertEqual(command[command.index('--role') + 1], 'button')

    def test_live_bigarrow_focuses_the_named_file_window(self):
        step = {
            'id': 'fill', 'label': 'Fill', 'action': 'Open the fill picker.',
            'target': {'name': 'Fill preset picker', 'role': 'AXButton',
                       'application': 'Numbers', 'window': 'Untitled2',
                       'source': 'accessibility'},
        }
        command = steps.live_bigarrow_command(step)
        self.assertEqual(command[command.index('--app') + 1], 'Numbers:Untitled2')
        normalized = steps.semantic_target(step['target'], 'Numbers')
        self.assertEqual(normalized['window'], 'Untitled2')

    def test_live_arrow_guide_advances_immediately_after_each_target_click(self):
        guide = [
            {'id': 'one', 'label': 'One', 'action': 'Click one.',
             'target': {'screen_bounds': [10, 20, 30, 40]}},
            {'id': 'two', 'label': 'Two', 'action': 'Click two.',
             'target': {'screen_bounds': [50, 60, 70, 80]}},
        ]
        calls = []
        def runner(command, **kwargs):
            calls.append(command)
            return subprocess.CompletedProcess(command, 0,
                                               stdout='{"dismissedReason":"clicked"}\n',
                                               stderr='')
        moments = iter((0.0, 1.0, 1.012, 2.0))
        result = steps.run_live_arrow_guide(
            guide, runner=runner, clock=lambda: next(moments))
        self.assertTrue(result['completed'])
        self.assertEqual(len(calls), 3)
        self.assertEqual(result['events'][1]['transition_ms'], 12.0)
        self.assertEqual(result['max_transition_ms'], 12.0)
        done = calls[-1]
        self.assertEqual(done[done.index('--text') + 1], 'Done')
        self.assertIn('--close-button', done)
        self.assertIn('green', done)
        self.assertEqual(result['completion_notification']['status'], 'dismissed')

    def test_live_arrow_guide_stops_when_arrow_is_closed_without_target_click(self):
        guide = [{'id': 'one', 'label': 'One', 'action': 'Click one.',
                  'target': {'screen_bounds': [10, 20, 30, 40]}},
                 {'id': 'two', 'label': 'Two', 'action': 'Click two.',
                  'target': {'screen_bounds': [50, 60, 70, 80]}}]
        def runner(command, **kwargs):
            return subprocess.CompletedProcess(command, 0,
                                               stdout='{"dismissedReason":"closed"}\n',
                                               stderr='')
        result = steps.run_live_arrow_guide(guide, runner=runner,
                                            clock=lambda: 1.0)
        self.assertFalse(result['completed'])
        self.assertEqual(result['stopped_at'], 1)
        self.assertEqual(len(result['events']), 1)

    def test_done_notification_focuses_the_app_and_has_a_close_button(self):
        guide = [{'id': 'save', 'action': 'Click Save.',
                  'target': {'application': 'Numbers', 'window': 'Budget',
                             'name': 'Save', 'source': 'accessibility'}}]
        command = steps.completion_bigarrow_command(guide)
        self.assertEqual(command[command.index('--window') + 1], 'Numbers:Budget')
        self.assertEqual(command[command.index('--text') + 1], 'Done')
        self.assertIn('--close-button', command)
        self.assertIn('--no-animation', command)

    def test_bigarrow_uses_verified_global_bounds_for_action_and_confirmation(self):
        step = {
            'label': 'Add orange', 'action': 'Click Add orange.',
            'observation': 'Orange added.',
            'target': {'screen_bounds': [100, 200, 80, 40]},
            'result_target': {'screen_bounds': [900, 20, 40, 40]},
        }
        action = steps.bigarrow_command(step, 'action', duration=12)
        confirmation = steps.bigarrow_command(step, 'confirmation')
        self.assertIn('100,200,80,40', action)
        self.assertIn('orange', action[action.index('--text') + 1].lower())
        self.assertIn('orange', confirmation[confirmation.index('--text') + 1].lower())
        self.assertIn('green', confirmation)
        with self.assertRaisesRegex(ValueError, 'global screen bounds'):
            steps.bigarrow_command({'target': {'bounds': [0.1, 0.1, 0.2, 0.2]}}, 'action')

    def test_evidence_view_rejects_unknown_mode_and_guide_path(self):
        with self.assertRaisesRegex(ValueError, 'completion or guide'):
            steps.evidence_view([], 'invented')
        with self.assertRaisesRegex(ValueError, 'manual or auto'):
            steps.evidence_view([], 'guide', 'invented')


if __name__ == '__main__':
    unittest.main()

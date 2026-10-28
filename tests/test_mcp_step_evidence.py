"""Ordered text and focused screenshot evidence for MCP app steps."""
from pathlib import Path
import struct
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

    def test_evidence_view_rejects_unknown_mode(self):
        with self.assertRaisesRegex(ValueError, 'completion or guide'):
            steps.evidence_view([], 'invented')


if __name__ == '__main__':
    unittest.main()

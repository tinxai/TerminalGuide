"""Native macOS toy tasks and their MCP examples."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave
import zlib

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import native_app_evidence as apps


class NativeAppEvidenceTests(unittest.TestCase):
    def test_all_requested_apps_have_safe_demo_configuration(self):
        self.assertTrue({'voice-memos', 'capcut', 'stickies', 'quicktime', 'weather'}
                        .issubset(apps.APP_CONFIG))
        self.assertTrue(apps.APP_CONFIG['voice-memos']['private'])
        self.assertTrue(apps.APP_CONFIG['capcut']['private'])
        self.assertFalse(apps.APP_CONFIG['weather']['private'])

    def test_private_windows_require_explicit_capture_permission(self):
        with patch.object(apps.sys, 'platform', 'darwin'):
            for app in ('voice-memos', 'capcut'):
                with self.assertRaisesRegex(ValueError, 'private data'):
                    apps.run_demo(app, screenshot=True)

    def test_quicktime_toy_tone_is_local_valid_wave(self):
        with tempfile.TemporaryDirectory() as temp:
            path = apps.create_test_tone(Path(temp) / 'tone.wav')
            with wave.open(str(path), 'rb') as source:
                self.assertEqual(source.getnchannels(), 1)
                self.assertEqual(source.getframerate(), 8000)
                self.assertEqual(source.getnframes(), 8000)

    def test_weather_task_uses_fixed_city(self):
        with patch.object(apps.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)), \
                patch.object(apps, 'run_osascript') as script, patch.object(apps.time, 'sleep'):
            artifact = apps.open_weather()
        self.assertEqual(artifact, 'Weather location: San Francisco')
        self.assertIn('San Francisco', script.call_args.args[0])

    def test_text_document_records_action_and_artifact(self):
        result = dict(application='QuickTime Player', action='Opened local tone.',
                      artifact='/tmp/tone.wav', captured_at='2026-10-28T00:00:00+00:00')
        document = apps.evidence_document(result)
        self.assertEqual(len(document['annotations']), 1)
        self.assertIn('QuickTime Player', document['source'])
        self.assertIn('/tmp/tone.wav', document['source'])

    def test_manual_guide_shows_action_target_without_acting(self):
        with tempfile.TemporaryDirectory() as temp:
            screenshot = Path(temp) / 'window.png'
            def chunk(kind, data):
                return (struct.pack('!I', len(data)) + kind + data
                        + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff))
            rows = (b'\0' + b'\x30\x80\xd0' * 20) * 10
            screenshot.write_bytes(
                b'\x89PNG\r\n\x1a\n'
                + chunk(b'IHDR', struct.pack('!IIBBBBB', 20, 10, 8, 2, 0, 0, 0))
                + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b''))
            with patch.object(apps.sys, 'platform', 'darwin'), \
                    patch.object(apps.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)), \
                    patch.object(apps.time, 'sleep'), \
                    patch.object(apps, 'capture_front_window',
                                 return_value={'screenshot': str(screenshot)}), \
                    patch('mcp_step_evidence.save_snapshot', return_value=['evidence']):
                result = apps.run_demo_trajectory('weather', guide_path='manual')
        self.assertEqual(result['status'], 'guided')
        self.assertFalse(result['task_completed'])
        self.assertEqual(result['guide_path'], 'manual')
        self.assertEqual(result['steps'][-1]['status'], 'completed')
        self.assertEqual(result['steps'][-1]['id'], 'adapter-action')
        manual_view = result['evidence_views']['guide_manual']
        self.assertFalse(manual_view['paused'])
        self.assertEqual(manual_view['execution'], 'point-and-decide')

    def test_each_app_has_mcp_tool_and_shell_test(self):
        server = (ROOT / 'examples/mcp/native_apps_server.py').read_text(encoding='utf-8')
        client = (ROOT / 'examples/mcp/native_apps_client.py').read_text(encoding='utf-8')
        harness = (ROOT / 'tests/test-native-apps-mcp-evidence.sh').read_text(encoding='utf-8')
        self.assertIn("--guide-path", client)
        self.assertIn('PAGEGUIDE_GUIDE_PATH', harness)
        self.assertIn('def live_arrow_guide', server)
        self.assertIn("'live_arrow_guide'", client)
        expected = {'voice-memos': 'voice_memos_demo', 'capcut': 'capcut_demo',
                    'stickies': 'stickies_demo', 'quicktime': 'quicktime_demo',
                    'weather': 'weather_demo'}
        for app, tool in expected.items():
            self.assertIn(f'def {tool}', server)
            script = ROOT / 'tests' / f'test-{app}-mcp-evidence.sh'
            result = subprocess.run(['sh', '-n', str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()

"""Native macOS toy tasks and their MCP examples."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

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

    def test_each_app_has_mcp_tool_and_shell_test(self):
        server = (ROOT / 'examples/mcp/native_apps_server.py').read_text(encoding='utf-8')
        expected = {'voice-memos': 'voice_memos_demo', 'capcut': 'capcut_demo',
                    'stickies': 'stickies_demo', 'quicktime': 'quicktime_demo',
                    'weather': 'weather_demo'}
        for app, tool in expected.items():
            self.assertIn(f'def {tool}', server)
            script = ROOT / f'test-{app}-mcp-evidence.sh'
            result = subprocess.run(['sh', '-n', str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()

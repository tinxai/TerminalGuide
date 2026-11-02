"""Voice input: recording command, text cleanup, error messages, and the command line."""
import json
from pathlib import Path
import sys
import unittest
from io import StringIO
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import voice


class VoiceTest(unittest.TestCase):
    def run_main(self, *argv):
        out, err = StringIO(), StringIO()
        with patch('sys.stdout', out), patch('sys.stderr', err):
            code = voice.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_record_command_uses_mono_16k(self):
        with patch.object(voice.sys, 'platform', 'darwin'):
            command = voice.record_command('/tmp/x.wav', '1', ffmpeg='/bin/ffmpeg')
        self.assertIn(':1', command)
        self.assertEqual(command[command.index('-ar') + 1], '16000')
        self.assertEqual(command[command.index('-ac') + 1], '1')

    def test_recording_needs_ffmpeg_and_macos(self):
        with patch.object(voice.shutil, 'which', return_value=None):
            with self.assertRaises(voice.VoiceError):
                voice.record_command('/tmp/x.wav')
        with patch.object(voice.sys, 'platform', 'linux'):
            with self.assertRaisesRegex(voice.VoiceError, '--file'):
                voice.record_command('/tmp/x.wav', ffmpeg='/bin/ffmpeg')

    def test_clean_collapses_whitespace(self):
        self.assertEqual(voice.clean('  open \n Numbers  '), 'open Numbers')

    def test_english_only_model_rejects_other_language(self):
        with patch.object(voice, 'python_with_whisper', return_value=Path('/x')):
            with self.assertRaisesRegex(voice.VoiceError, 'English'):
                voice.transcribe('a.wav', 'base.en', 'fr')

    def test_missing_engine_says_how_to_install(self):
        with patch.object(voice, 'python_with_whisper', return_value=None):
            code, _, err = self.run_main('--file', __file__)
        self.assertEqual(code, 1)
        self.assertIn('--install', err)

    def test_file_is_transcribed_and_printed(self):
        with patch.object(voice, 'python_with_whisper', return_value=Path('/x')), \
             patch.object(voice, 'transcribe', return_value={'text': ' Open  Numbers ', 'language': 'en'}):
            code, out, _ = self.run_main('--file', __file__, '--no-copy', '--json')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), {'text': 'Open Numbers', 'language': 'en', 'copied': False})

    def test_silence_is_an_error_not_an_empty_message(self):
        with patch.object(voice, 'python_with_whisper', return_value=Path('/x')), \
             patch.object(voice, 'transcribe', return_value={'text': '  ', 'language': 'en'}):
            code, out, err = self.run_main('--file', __file__)
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('No speech', err)

    def test_missing_file_and_bad_seconds(self):
        with patch.object(voice, 'python_with_whisper', return_value=Path('/x')):
            self.assertEqual(self.run_main('--file', '/nope/a.wav')[0], 1)
            self.assertEqual(self.run_main('--seconds', '99999')[0], 1)


if __name__ == '__main__':
    unittest.main()

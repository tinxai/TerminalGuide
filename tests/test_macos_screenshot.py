"""Native macOS application screenshot evidence."""
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import evidence_image
import macos_screenshot as screenshots


def png():
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)
    pixels = zlib.compress(b'\0\xff\x80\0')
    return (evidence_image.SIGNATURE + chunk(b'IHDR', struct.pack('!IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', pixels) + chunk(b'IEND', b''))


class MacOSScreenshotTests(unittest.TestCase):
    def test_scriptable_application_returns_front_window_id(self):
        completed = subprocess.CompletedProcess(['osascript'], 0, stdout='123\n', stderr='')
        with patch.object(screenshots.subprocess, 'run', return_value=completed):
            self.assertEqual(screenshots.front_window_id('Calendar'), 123)

    def test_non_scriptable_application_uses_coregraphics_fallback(self):
        failed = subprocess.CompletedProcess(['osascript'], 1, stdout='', stderr='not scriptable')
        found = subprocess.CompletedProcess(['swift'], 0, stdout='456\n', stderr='')
        with patch.object(screenshots.subprocess, 'run', return_value=failed), \
                patch.object(screenshots, 'swift_window_tool', return_value=found):
            self.assertEqual(screenshots.front_window_id('Progress Tracker'), 456)

    def test_capture_validates_and_returns_png(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'window.png'
            def run(command, **kwargs):
                if command[0] == 'screencapture':
                    output.write_bytes(png())
                return subprocess.CompletedProcess(command, 0, stdout='', stderr='')
            with patch.object(screenshots.platform, 'system', return_value='Darwin'), \
                    patch.object(screenshots, 'require_capture_access'), \
                    patch.object(screenshots, 'front_window_id', return_value=789), \
                    patch.object(screenshots.subprocess, 'run', side_effect=run):
                result = screenshots.capture_front_window('Numbers', output, wait=0)
            self.assertEqual(result['window_id'], 789)
            self.assertEqual(evidence_image.png_size(output.read_bytes()), (1, 1))

    def test_rejects_unsafe_application_names(self):
        with self.assertRaisesRegex(ValueError, 'unsupported characters'):
            screenshots.front_window_id('Calendar" & do shell script')


if __name__ == '__main__':
    unittest.main()

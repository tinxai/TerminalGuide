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
        self.assertNotEqual(calls[-1]['screenshot']['sha256'],
                            calls[-1]['original_screenshot']['sha256'])
        self.assertEqual(calls[-1]['annotations'][0]['start_line'], 3)
        self.assertEqual(calls[-1]['annotations'][0]['end_line'], 4)

    def test_normalized_region_is_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            image = Path(temp) / 'window.png'
            image.write_bytes(png())
            _, region = steps.normalized_region(str(image), (0.9, 0.8, 0.5, 0.5))
        self.assertEqual(region['width'], 2)
        self.assertEqual(region['height'], 2)


if __name__ == '__main__':
    unittest.main()

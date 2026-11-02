"""Animated (multi-frame) evidence: frame storage, GIF assembly, snapshot round-trip."""
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import evidence_image as images
import herdr_integration as integration
import pageguide as pg


def png(width=4, height=3, fill=b'\xff\x80\0'):
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)
    body = zlib.compress((b'\0' + fill * width) * height)
    return (images.SIGNATURE + chunk(b'IHDR', struct.pack('!IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', body) + chunk(b'IEND', b''))


class AnimatedEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'))
        self.env.start(); self.addCleanup(self.env.stop)
        self.frames = []
        for i, fill in enumerate((b'\xff\0\0', b'\0\xff\0', b'\0\0\xff')):
            path = self.root / f'frame-{i}.png'
            path.write_bytes(png(8, 6, fill))
            self.frames.append(path)
        self.still = self.root / 'still.png'; self.still.write_bytes(png(8, 6, b'\x20\xb3\x4b'))
        self.source = self.root / 'source.txt'; self.source.write_text('Diagram built through MCP\n')
        self.doc = pg.make_document(str(self.source))
        self.doc['annotations'] = pg.validate_notes(
            [dict(start_line=1, label='Verified build', note='Animation of the build.', quote='Diagram built through MCP')],
            self.doc['lines'])

    # ---- frame reading / validation -------------------------------------

    def test_read_frames_shares_one_size(self):
        frames = images.read_frames([str(p) for p in self.frames])
        self.assertEqual(len(frames), 3)
        self.assertEqual({(f['width'], f['height']) for f in frames}, {(8, 6)})

    def test_read_frames_rejects_mismatched_size(self):
        odd = self.root / 'odd.png'; odd.write_bytes(png(4, 3))
        with self.assertRaisesRegex(ValueError, 'share one size'):
            images.read_frames([str(self.frames[0]), str(odd)])

    def test_read_frames_rejects_too_many(self):
        with patch.object(images, 'MAX_FRAMES', 2), self.assertRaises(ValueError):
            images.read_frames([str(p) for p in self.frames])

    def test_frame_delay_bounds(self):
        for bad in (0, 10, 10001, 1.5, True, '600'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                images.validate_frame_delay(bad)
        self.assertEqual(images.validate_frame_delay(600), 600)

    # ---- GIF assembly ---------------------------------------------------

    def _assert_valid_gif(self, path):
        data = Path(path).read_bytes()
        self.assertIn(data[:6], (b'GIF89a', b'GIF87a'))
        self.assertEqual(struct.unpack('<HH', data[6:10]), (8, 6))
        self.assertEqual(data[-1], 0x3b)  # trailer
        self.assertNotIn(b'NETSCAPE2.0', data)  # one-shot: final frame remains visible

    def test_write_gif_default(self):
        out = self.root / 'build.gif'
        images.write_gif([str(p) for p in self.frames] + [str(self.still)], out, delay_ms=600)
        self._assert_valid_gif(out)

    def test_write_gif_pure_encoder(self):
        # Exercise the dependency-free encoder regardless of whether Pillow exists.
        out = self.root / 'pure.gif'
        frame_bytes = [p.read_bytes() for p in self.frames]
        images._write_gif_pure(frame_bytes, out, 600)
        self._assert_valid_gif(out)

    # ---- snapshot round-trip -------------------------------------------

    def save(self):
        return integration.save_snapshot(
            self.doc, screenshot=self.still,
            frames=[str(p) for p in self.frames] + [str(self.still)],
            frame_delay_ms=600, source_url='https://example.com/canvas')[0]['url']

    def test_frames_survive_artifact_deletion(self):
        url = self.save()
        for p in self.frames: p.unlink()
        self.still.unlink(); self.source.unlink()
        loaded, _ = integration.load_snapshot(url)
        self.assertEqual(len(loaded['frames']), 4)
        self.assertEqual(loaded['frame_delay_ms'], 600)
        self.assertEqual(loaded['version'], 2)
        self.assertEqual(images.validate_screenshot(loaded['frames'][0]), png(8, 6, b'\xff\0\0'))

    def test_frames_require_still_screenshot(self):
        with self.assertRaisesRegex(ValueError, 'still screenshot'):
            integration.save_snapshot(self.doc, frames=[str(self.frames[0])])

    def test_tampered_frame_rejected(self):
        url = self.save()
        path = next((self.root / 'state/pageguide/evidence').glob('*.json'))
        saved = json.loads(path.read_text()); saved['frames'][1]['sha256'] = '0' * 64
        path.write_text(json.dumps(saved))
        with self.assertRaises(ValueError):
            integration.load_snapshot(url)

    def test_frame_size_must_match_still(self):
        mismatch = self.root / 'mismatch.png'; mismatch.write_bytes(png(4, 3))
        with self.assertRaisesRegex(ValueError, 'match the still'):
            images.validate_frames(
                [images.read_screenshot(str(self.frames[0]))],
                images.read_screenshot(str(mismatch)))


if __name__ == '__main__':
    unittest.main()

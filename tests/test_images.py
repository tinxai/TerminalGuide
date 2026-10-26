"""Image evidence retention, integrity, protocol framing, and pane controls."""
import base64
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch
import zlib

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import evidence_image as images
import herdr_integration as integration
import pageguide as pg


def png(width=4, height=3):
    def chunk(kind, data):
        return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)
    return images.SIGNATURE + chunk(b'IHDR', struct.pack('!IIBBBBB', width, height, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress((b'\0' + b'\xff\x80\0' * width) * height)) + chunk(b'IEND', b'')


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'))
        self.env.start(); self.addCleanup(self.env.stop)
        self.image = self.root / 'evidence.png'; self.image.write_bytes(png())
        self.source = self.root / 'source.txt'; self.source.write_text('Cart\nBananas: quantity 2\n')
        self.doc = pg.make_document(str(self.source))
        self.doc['annotations'] = pg.validate_notes([dict(start_line=2, label='Cart contents', note='Two bananas in this test fixture.', quote='Bananas: quantity 2')], self.doc['lines'])

    def save(self):
        url = integration.save_snapshot(self.doc, screenshot=self.image, source_url='https://example.com/cart')[0]['url']
        return url, integration.load_snapshot(url)[0]

    def test_image_and_text_survive_artifact_deletion(self):
        url, doc = self.save()
        self.image.unlink(); self.source.unlink()
        loaded, _ = integration.load_snapshot(url)
        self.assertEqual(images.validate_screenshot(loaded['screenshot']), png())
        self.assertEqual(loaded['source'], 'Cart\nBananas: quantity 2\n')
        self.assertEqual(loaded['source_url'], 'https://example.com/cart')
        self.assertEqual(loaded['version'], 2)
        path = next((self.root / 'state/pageguide/evidence').glob('*.json'))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn('Screenshot: 4x3 PNG', integration.plain_excerpt(doc, 0))

    def test_invalid_images_and_tampering_rejected(self):
        url, doc = self.save()
        for field, value in [('sha256', '0' * 64), ('width', 100), ('png_base64', '!!!')]:
            bad = dict(doc['screenshot'], **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError): images.validate_screenshot(bad)
        for data in [b'not png', png()[:-4], png() + b'trailing', png().replace(b'IDAT', b'JUNK')]:
            with self.subTest(data=data[:12]), self.assertRaises(ValueError): images.png_size(data)
        path = next((self.root / 'state/pageguide/evidence').glob('*.json'))
        saved = json.loads(path.read_text()); saved['screenshot']['height'] = 999
        path.write_text(json.dumps(saved))
        with self.assertRaisesRegex(ValueError, 'dimensions'): integration.load_snapshot(url)

    def test_image_bounds_and_source_url(self):
        with self.assertRaises(ValueError): images.png_size(images.SIGNATURE + b'\0' * 20)
        with patch.object(images, 'MAX_IMAGE_PIXELS', 2), self.assertRaises(ValueError): images.png_size(png())
        for url in ['javascript:alert(1)', 'file:///etc/passwd', 'https://user:secret@example.com']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                integration.save_snapshot(self.doc, screenshot=self.image, source_url=url)

    def test_kitty_upload_place_crop_and_cleanup(self):
        # Use incompressible image pixels to force a multi-chunk upload.
        def chunk(kind, data): return struct.pack('!I', len(data)) + kind + data + struct.pack('!I', zlib.crc32(kind + data) & 0xffffffff)
        raw = images.SIGNATURE + chunk(b'IHDR', struct.pack('!IIBBBBB', 64, 64, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(b''.join(b'\0' + os.urandom(192) for _ in range(64)))) + chunk(b'IEND', b'')
        self.image.write_bytes(raw)
        stream = io.BytesIO(); viewer = images.KittyImage(images.read_screenshot(self.image), stream)
        viewer.draw(8, 3, 10, 40)
        viewer.hide(); viewer.draw(8, 3, 10, 40, zoom=2, pan_x=1, pan_y=1); viewer.close()
        output = stream.getvalue()
        frames = re.findall(rb'\x1b_G([^;]*);(.*?)\x1b\\', output, re.S)
        uploads = []
        for control, data in frames:
            if control.startswith((b'a=t,',b'a=T,')): uploads.append(b'')
            if data: uploads[-1] += data
        self.assertEqual(base64.b64decode(uploads[0]), raw)
        self.assertEqual(images.png_size(base64.b64decode(uploads[1])), (32,32))
        self.assertTrue(all(len(data) <= 4096 for _, data in frames))
        self.assertNotIn(b'x=32,y=32', output)  # Crop pixels, not terminal rectangles.
        self.assertIn(b'C=1,c=20,r=10', output)
        self.assertIn(b'a=d,d=I,i=', output)
        self.assertNotIn(b'd=A', output)  # Never delete images owned by others.

    def test_pane_image_text_zoom_and_cleanup(self):
        import curses
        _, doc = self.save()
        screen = MagicMock(); screen.getmaxyx.return_value = (30, 120)
        screen.getch.side_effect = [ord('i'), ord('+'), curses.KEY_RIGHT, ord('t'), ord('q')]
        with patch.object(images, 'KittyImage') as graphic, patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        viewer = graphic.return_value
        self.assertGreaterEqual(viewer.draw.call_count, 3)
        self.assertGreater(viewer.draw.call_args.kwargs['zoom'], 1)
        self.assertGreater(viewer.draw.call_args.kwargs['pan_x'], 0.5)
        viewer.close.assert_called_once()
        self.assertTrue(any('Bananas: quantity 2' in c.args[2] for c in screen.addnstr.call_args_list))
        import web_evidence
        with patch.object(images, 'KittyImage') as graphic, patch.object(web_evidence, 'run_terminal', side_effect=RuntimeError('test')):
            with self.assertRaises(RuntimeError): integration.view_terminal(doc, 0)
            graphic.return_value.close.assert_called_once()

    def test_redraw_replaces_cached_placement_without_reupload(self):
        stream = io.BytesIO()
        viewer = images.KittyImage(images.read_screenshot(self.image), stream)
        # Identical redraws must still reach a multiplexer's placement cache.
        for _ in range(3): viewer.draw(5, 0, 20, 100)
        frames = re.findall(rb'\x1b_G([^;]*);(.*?)\x1b\\', stream.getvalue(), re.S)
        placements = [dict(item.split(b'=', 1) for item in control.split(b','))
                      for control, _ in frames if control.startswith((b'a=p,',b'a=T,'))]
        self.assertEqual([p[b'p'] for p in placements], [b'1', b'2', b'3'])
        self.assertEqual(sum(control.startswith((b'a=t,',b'a=T,')) for control, _ in frames), 1)
        deletes = [control for control, _ in frames if control.startswith(b'a=d,')]
        self.assertEqual(len(deletes), 2)
        self.assertIn(b'p=1,', deletes[0]); self.assertIn(b'p=2,', deletes[1])
        self.assertTrue(all(b'd=i,' in control for control in deletes))
        viewer.close()

    def test_initial_upload_contains_placement_and_is_positioned_before_its_pixels(self):
        stream=io.BytesIO();viewer=images.KittyImage(images.read_screenshot(self.image),stream)
        viewer.draw(5,0,20,100)
        output=stream.getvalue()
        frames=re.findall(rb'\x1b_G([^;]*);(.*?)\x1b\\',output,re.S)
        self.assertEqual(len(frames),1)
        control,payload=frames[0]
        self.assertTrue(control.startswith(b'a=T,f=100,t=d,'))
        self.assertIn(b'p=1,',control);self.assertIn(b'C=1,',control)
        self.assertLess(output.index(b'\x1b7\x1b['),output.index(b'\x1b_G'))
        self.assertEqual(base64.b64decode(payload),png())
        # Recovering a missed first upload uses fresh image identity without
        # altering pixels or requiring the user to zoom.
        original_id=viewer.identifier
        viewer.draw(5,0,20,100,force_upload=True)
        self.assertNotEqual(original_id,viewer.identifier)
        frames=re.findall(rb'\x1b_G([^;]*);(.*?)\x1b\\',stream.getvalue(),re.S)
        uploads=[(c,p) for c,p in frames if c.startswith(b'a=T,')]
        self.assertEqual(len(uploads),2)
        self.assertEqual(uploads[0][1],uploads[1][1])
        self.assertTrue(frames[-1][0].startswith(b'a=d,d=I,'))

    def test_image_fits_terminal_cells_without_wide_strip(self):
        for rows, cols, cells in [(8, 90, (8, 16)), (24, 90, (10, 20)), (15, 40, (12, 24))]:
            for width, height in [(1280, 900), (900, 1280), (2000, 200), (200, 2000)]:
                with self.subTest(rows=rows, cols=cols, width=width, height=height):
                    fitted_rows, fitted_cols = images.fit_cells(width, height, rows, cols, cells)
                    self.assertLessEqual(fitted_rows, rows)
                    self.assertLessEqual(fitted_cols, cols)
                    scale = min(cols * cells[0] / width, rows * cells[1] / height)
                    self.assertLess(abs(fitted_cols * cells[0] - width * scale), cells[0] + 1)
                    self.assertLess(abs(fitted_rows * cells[1] - height * scale), cells[1] + 1)
        # The reported 1280x900 bug: a 90-column region must not be filled
        # edge-to-edge while its height is constrained to a handful of rows.
        self.assertEqual(images.fit_cells(1280, 900, 8, 90), (8, 22))

    def test_short_pane_defaults_to_large_image(self):
        import curses
        _, doc = self.save()
        screen = MagicMock(); screen.getmaxyx.return_value = (16, 100)
        screen.getch.side_effect = [ord('q')]
        with patch.object(images, 'KittyImage') as graphic, patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        self.assertGreaterEqual(graphic.return_value.draw.call_args.args[2], 8)
        self.assertTrue(any('[V Image]' in call.args[2] for call in screen.addnstr.call_args_list))

    def test_cite_cli_embeds_screenshot(self):
        notes = self.root / 'notes.json'; notes.write_text(json.dumps(self.doc['annotations']))
        result = subprocess.run([sys.executable, str(SCRIPTS / 'pageguide.py'), 'cite', str(self.source), '--annotations', str(notes), '--screenshot', str(self.image), '--source-url', 'https://example.com/cart', '--json'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc, _ = integration.load_snapshot(json.loads(result.stdout)[0]['url'])
        self.assertEqual(images.validate_screenshot(doc['screenshot']), png())

    def test_original_screenshot_toggle_and_cleanup(self):
        import curses
        url=integration.save_snapshot(self.doc,screenshot=self.image,original_screenshot=self.image)[0]['url']
        doc,_=integration.load_snapshot(url)
        self.image.unlink()
        self.assertEqual(images.validate_screenshot(doc['original_screenshot']),png())
        annotated,original=MagicMock(),MagicMock()
        screen=MagicMock();screen.getmaxyx.return_value=(30,120)
        screen.getch.side_effect=[ord('o'),ord('o'),ord('q')]
        with patch.object(images,'KittyImage',side_effect=[annotated,original]),patch.object(curses,'wrapper',side_effect=lambda fn: fn(screen)),patch.object(curses,'curs_set'),patch.object(curses,'mousemask'),patch.object(curses,'has_colors',return_value=False):
            integration.view_terminal(doc,0)
        self.assertEqual(annotated.draw.call_count,2)
        self.assertEqual(original.draw.call_count,1)
        annotated.close.assert_called_once();original.close.assert_called_once()
        self.assertTrue(any('Original' in c.args[2] for c in screen.addnstr.call_args_list))

    @unittest.skipUnless(os.name == 'posix', 'Requires a Unix pseudoterminal')
    def test_real_terminal_recovers_a_lost_first_frame_without_user_input(self):
        import fcntl,pty,select,termios,time
        url,_=self.save()
        master,slave=pty.openpty()
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',30,120,0,0))
        process=subprocess.Popen([sys.executable,str(SCRIPTS/'herdr_integration.py'),'show',url],
            stdin=slave,stdout=slave,stderr=slave,env=dict(os.environ,TERM='xterm-256color'))
        os.close(slave);output=b''
        try:
            deadline=time.monotonic()+3
            while output.count(b'a=T,f=100')<2 and time.monotonic()<deadline:
                if select.select([master],[],[],.05)[0]:output+=os.read(master,65536)
            # Drop the first complete display transaction, as a late-attached
            # relay would. The next transaction is self-contained at fit zoom.
            frames=re.findall(rb'\x1b_G([^;]*);(.*?)\x1b\\',output,re.S)
            displays=[(c,p) for c,p in frames if c.startswith(b'a=T,')]
            self.assertEqual(len(displays),2)
            self.assertEqual(base64.b64decode(displays[1][1]),png())
            self.assertNotEqual(displays[0][0].split(b'i=')[1].split(b',')[0],
                                displays[1][0].split(b'i=')[1].split(b',')[0])
            # The retry is bounded, not an endless repaint/upload timer.
            stop=time.monotonic()+.35
            while time.monotonic()<stop:
                if select.select([master],[],[],.05)[0]:output+=os.read(master,65536)
            self.assertEqual(output.count(b'a=T,f=100'),2)
            os.write(master,b'q');self.assertEqual(process.wait(timeout=3),0)
        finally:
            if process.poll() is None:process.terminate();process.wait(timeout=3)
            os.close(master)

    @unittest.skipUnless(os.name == 'posix', 'Requires a Unix pseudoterminal')
    def test_real_terminal_streams_image_and_removes_it_on_close(self):
        import fcntl
        import pty
        import select
        import termios
        import time
        url, _ = self.save()
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 30, 120, 0, 0))
        process = subprocess.Popen([sys.executable, str(SCRIPTS / 'herdr_integration.py'), 'show', url],
                                   stdin=slave, stdout=slave, stderr=slave,
                                   env=dict(os.environ, TERM='xterm-256color'))
        os.close(slave)
        output = b''
        try:
            deadline = time.monotonic() + 5
            while b'a=T,f=100' not in output and time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]: output += os.read(master, 65536)
            self.assertIn(b'a=T,f=100,t=d', output)
            self.assertIn(b'WEB EVIDENCE', output)
            os.write(master, b'rabc')  # Former code shortcuts must not hide web evidence.
            while output.count(b'a=p,i=') < 4 and time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]: output += os.read(master, 65536)
            self.assertGreaterEqual(output.count(b'a=p,i='), 4)
            self.assertIn(b'a=d,d=i,i=', output)  # Replace placements, keep PNG data.
            os.write(master, b't')
            while b'Bananas: quantity 2' not in output and time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]: output += os.read(master, 65536)
            self.assertIn(b'Bananas: quantity 2', output)
            self.assertNotIn(b'a=d,d=I,i=', output)  # No viewport change yet.
            os.write(master, b'q')
            while time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]:
                    try: output += os.read(master, 65536)
                    except OSError: break
                if process.poll() is not None: break
            self.assertEqual(process.wait(timeout=3), 0)
            self.assertIn(b'a=d,d=I,i=', output)
        finally:
            if process.poll() is None: process.kill(); process.wait()
            os.close(master)


if __name__ == '__main__': unittest.main()

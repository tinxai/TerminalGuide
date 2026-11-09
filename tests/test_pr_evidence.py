"""Commit-pinned PR evidence, using temporary repositories and local snapshots."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'))
import pr_evidence as pr

try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipUnless(Image, 'Pillow required for code screenshots')
class PREvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'
        self.root.mkdir()
        self.state = patch.dict(os.environ, {'XDG_STATE_HOME': str(Path(self.temp.name) / 'state')})
        self.state.start()
        self.addCleanup(self.state.stop)
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Test')
        (self.root / 'before.py').write_text('answer = 1\n')
        (self.root / 'delete.txt').write_text('removed\n')
        (self.root / 'rename.txt').write_text('rename unchanged\n')
        self.save('base')
        self.base = pr.commit(self.root, 'HEAD')
        (self.root / 'before.py').write_text('answer = 2\n')
        (self.root / 'delete.txt').unlink()
        (self.root / 'rename.txt').rename(self.root / 'renamed file.txt')
        (self.root / 'new\tfile.txt').write_text('hello\n')
        (self.root / 'binary.bin').write_bytes(b'\0\x01\x02')
        self.save('head')
        self.head = pr.commit(self.root, 'HEAD')
        self.output = Path(self.temp.name) / 'report'

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True)

    def save(self, message):
        self.git('add', '-A')
        self.git('commit', '-qm', message)

    def build(self, attachments=None):
        return pr.build(self.root, self.base, 'HEAD', self.output, attachments)

    def test_all_files_have_diff_and_png_and_citations(self):
        result = self.build()
        self.assertEqual(len(result['files']), 5)
        self.assertEqual({f['status'][0] for f in result['files']}, {'A', 'M', 'D', 'R'})
        for item in result['files']:
            self.assertTrue((self.output / item['patch_file']).exists())
            self.assertTrue(item['code_citations'])
            self.assertTrue(item['screenshot_citations'])
            self.assertEqual(item['behavior_status'], 'not-tested')
            Image.open(self.output / item['code_images'][0]).verify()
        self.assertTrue((self.output / 'index.html').exists())
        from herdr_integration import load_snapshot
        collection, _ = load_snapshot(result['walkthrough_citations'][0]['url'])
        self.assertEqual(collection['kind'], 'collection')
        self.assertEqual(len(collection['items']), sum(len(f['code_images']) for f in result['files']))
        self.assertEqual(json.loads((self.output / 'manifest.json').read_text())['head_sha'], self.head)

    def test_excludes_uncommitted_changes(self):
        (self.root / 'before.py').write_text('SECRET_UNCOMMITTED\n')
        result = self.build()
        self.assertTrue(result['dirty_worktree'])
        self.assertNotIn('SECRET_UNCOMMITTED', json.dumps(result))

    def test_merge_base_not_base_tip(self):
        self.git('checkout', '-qb', 'other', self.base)
        (self.root / 'base-only.txt').write_text('not a PR change\n')
        self.save('base advances')
        self.git('checkout', '--detach', self.head)
        result = pr.build(self.root, 'other', self.head, self.output)
        self.assertEqual(result['merge_base_sha'], self.base)
        self.assertNotIn('base-only.txt', [f['path'] for f in result['files']])

    def attachment(self, **overrides):
        image = Path(self.temp.name) / 'app.png'
        Image.new('RGB', (300, 200), 'white').save(image)
        item = dict(path='before.py', kind='app-screenshot', image='app.png',
                    note='Fixture only, not a real app test.', region=[100, 90, 80, 40])
        item.update(overrides)
        source = Path(self.temp.name) / 'attachments.json'
        source.write_text(json.dumps(dict(head_sha=self.head, items=[item])))
        return source

    def test_supplied_screenshot_and_original_are_distinct(self):
        result = self.build(self.attachment())
        item = next(f for f in result['files'] if f['path'] == 'before.py')
        self.assertEqual(item['behavior_status'], 'supplied-capture-not-verified')
        attached = item['attachments'][0]
        self.assertNotEqual((self.output / attached['image']).read_bytes(),
                            (self.output / attached['original']).read_bytes())
        self.assertTrue(attached['citations'])

    def test_stale_attachment_rejected_before_output_created(self):
        source = self.attachment()
        data = json.loads(source.read_text())
        data['head_sha'] = self.base
        source.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.build(source)
        self.assertFalse(self.output.exists())

    def test_unknown_path_rejected(self):
        with self.assertRaisesRegex(ValueError, 'changed-file'):
            self.build(self.attachment(path='unknown'))

    def test_real_overlay_is_not_redrawn(self):
        source = self.attachment(kind='real-overlay', region=None)
        result = self.build(source)
        attached = next(f for f in result['files'] if f['path'] == 'before.py')['attachments'][0]
        self.assertEqual((self.output / attached['image']).read_bytes(),
                         (self.output / attached['original']).read_bytes())

    def test_refuses_existing_output(self):
        self.output.mkdir()
        with self.assertRaises(FileExistsError):
            self.build()

    def test_no_changes(self):
        with self.assertRaisesRegex(ValueError, 'No committed changes'):
            pr.build(self.root, self.head, self.head, self.output)

    def test_paginated_code(self):
        images = pr.code_images('+line\n' * 100, Path(self.temp.name), 'pages')
        self.assertEqual(len(images), 3)


if __name__ == '__main__':
    unittest.main()

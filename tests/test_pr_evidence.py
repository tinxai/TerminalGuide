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
        self.state = patch.dict(os.environ, {'XDG_STATE_HOME': str(Path(self.temp.name) / 'state'),
                                           'XDG_CACHE_HOME': str(Path(self.temp.name) / 'cache')})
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
        # Keep orchestration tests focused: full code rendering is exercised by
        # the all-files integration and pagination tests; visual adapters remain real.
        if self._testMethodName not in ('test_all_files_have_diff_and_png_and_citations', 'test_paginated_code'):
            def quick_code_image(patch, output, prefix, **kwargs):
                name = prefix + '-1.png'
                Image.new('RGB', (1600, 24), '#0f172a').save(output / name)
                return [name]
            render_patch = patch.object(pr, 'code_images', side_effect=quick_code_image)
            render_patch.start()
            self.addCleanup(render_patch.stop)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True)

    def save(self, message):
        self.git('add', '-A')
        self.git('commit', '-qm', message)

    def build(self, attachments=None):
        return pr.build(self.root, self.base, 'HEAD', self.output, attachments)

    def test_all_files_have_diff_and_png_and_citations(self):
        result = pr.build(self.root, self.base, 'HEAD', self.output, full_code=True)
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

    def diagram_attachment(self):
        workspace = Path(self.temp.name) / 'workspace.json'
        workspace.write_text(json.dumps(dict(version=1, title='Fixture architecture',
            root=str(self.root), view='diagram', files=[dict(path='before.py', annotations=[
                dict(id='answer', start_line=1, end_line=1, label='Answer',
                     quote='answer = 2', note='Fixture source, not a runtime trace.')])],
            flow=[dict(id='answer', label='Answer', file='before.py', annotation='answer')], edges=[])))
        source = Path(self.temp.name) / 'diagram.json'
        source.write_text(json.dumps(dict(head_sha=self.head, items=[dict(
            path='before.py', kind='diagram', workspace='workspace.json', note='Fixture architecture.')])) )
        return source

    def test_source_backed_diagram_uses_existing_renderer(self):
        result = self.build(self.diagram_attachment())
        item = next(f for f in result['files'] if f['path'] == 'before.py')
        visual = item['attachments'][0]
        self.assertEqual(visual['kind'], 'diagram')
        self.assertTrue(visual['workspace_citations'])
        self.assertEqual(item['behavior_status'], 'not-tested')
        Image.open(self.output / visual['image']).verify()

    def test_diagram_reads_committed_source_without_changing_dirty_checkout(self):
        source = self.diagram_attachment()
        (self.root / 'before.py').write_text('answer = 2\n# dirty\n')
        result = self.build(source)
        visual = next(f for f in result['files'] if f['path'] == 'before.py')['attachments'][0]
        self.assertEqual(visual['source_commit'], self.head)
        self.assertIn('# dirty', (self.root / 'before.py').read_text())

    def test_before_after_diagrams_identify_added_database(self):
        (self.root / 'app.py').write_text('def save_report(report):\n    return dict(report)\n')
        self.save('before storage')
        self.base = pr.commit(self.root, 'HEAD')
        before_source = (self.root / 'app.py').read_text()
        (self.root / 'app.py').write_text('from store import persist\n\ndef save_report(report):\n    return persist(report)\n')
        (self.root / 'store.py').write_text('import sqlite3\n\ndef persist(report):\n    return sqlite3.connect("reports.db")\n')
        self.save('add database')
        self.head = pr.commit(self.root, 'HEAD')
        files = []
        for version in ('base', 'head'):
            paths = ['app.py'] + (['store.py'] if version == 'head' else [])
            entries, flow = [], []
            for path in paths:
                text = before_source if version == 'base' else (self.root / path).read_text()
                key = 'app' if path == 'app.py' else 'database'
                entries.append(dict(path=path, annotations=[dict(id=key, start_line=1,
                    end_line=len(text.splitlines()), quote=text.splitlines()[0], label=key, note='Fixture source.')]))
                flow.append(dict(id=key, label=key, file=path, annotation=key,
                                 kind='database' if key == 'database' else 'service'))
            workspace = Path(self.temp.name) / (version + '-workspace.json')
            workspace.write_text(json.dumps(dict(version=1, root=str(self.root), title=version,
                files=entries, flow=flow, edges=[{'from':'app','to':'database','label':'opens store'}]
                if version == 'head' else [])))
            files.append(dict(path='app.py', kind='diagram', version=version, workspace=workspace.name, note='Fixture graph.'))
        source = Path(self.temp.name) / 'diagrams.json'
        source.write_text(json.dumps(dict(head_sha=self.head, items=files)))
        result = self.build(source)
        item = next(f for f in result['files'] if f['path'] == 'app.py')
        self.assertEqual(item['diagram_comparison']['delta']['added'], ['database'])
        self.assertEqual(len(item['diagram_comparison']['delta']['added_edges']), 1)
        self.assertEqual(item['attachments'][0]['source_commit'], self.base)
        self.assertEqual(item['attachments'][1]['source_commit'], self.head)
        self.assertEqual(pr.commit(self.root, 'HEAD'), self.head)

    def test_paired_app_captures_have_labelled_ui_comparison(self):
        source = Path(self.temp.name) / 'ui.json'
        items = []
        for version, color, label in [('base', 'white', 'Export'), ('head', 'lightblue', 'Export report')]:
            image = Path(self.temp.name) / (version + '-ui.png')
            Image.new('RGB', (1000, 700), color).save(image)
            items.append(dict(path='before.py', kind='app-screenshot', version=version,
                image=image.name, region=[100, 220, 240, 55], ui_label=label, note='Synthetic fixture, not an app test.'))
        source.write_text(json.dumps(dict(head_sha=self.head, items=items)))
        item = next(f for f in self.build(source)['files'] if f['path'] == 'before.py')
        self.assertEqual(item['ui_comparison']['status'], 'different-captures')
        self.assertEqual(item['attachments'][0]['phase'], 'BEFORE')
        self.assertEqual(item['attachments'][1]['phase'], 'AFTER')
        self.assertEqual(item['behavior_status'], 'supplied-capture-not-verified')

    def test_authored_code_notes(self):
        source = Path(self.temp.name) / 'notes.json'
        note = 'Update the answer from one to two.'
        source.write_text(json.dumps(dict(head_sha=self.head, items=[], code_notes={'before.py': note})))
        result = self.build(source)
        item = next(f for f in result['files'] if f['path'] == 'before.py')
        self.assertEqual(item['authored_note'], note)
        with Image.open(self.output / item['code_images'][0]) as image:
            self.assertEqual(image.width, 1600)

    def test_invalid_code_notes_rejected(self):
        source = Path(self.temp.name) / 'notes.json'
        source.write_text(json.dumps(dict(head_sha=self.head, items=[], code_notes={'unknown': 'Not a changed file.'})))
        with self.assertRaisesRegex(ValueError, 'code_notes'):
            self.build(source)
        self.assertFalse(self.output.exists())

    def test_diff_rows_use_real_source_numbers(self):
        from pr_render import diff_rows
        rows = diff_rows('--- a/x.py\n+++ b/x.py\n@@ -20,2 +30,2 @@\n-old\n+new\n context\n')
        self.assertEqual(rows[0][3], 'meta')
        self.assertIn((20, '', 'old', '-'), rows)
        self.assertIn(('', 30, 'new', '+'), rows)
        self.assertIn((21, 31, 'context', ' '), rows)

    def test_pdf_before_after_quotes_and_arrows(self):
        try:
            import pymupdf as fitz
        except ImportError:
            self.skipTest('Optional PyMuPDF required')
        def pdf(label):
            with fitz.open() as doc:
                page = doc.new_page()
                page.insert_text((80, 120), label)
                return doc.tobytes()
        (self.root / 'report.pdf').write_bytes(pdf('Before label'))
        self.save('base pdf')
        self.base = pr.commit(self.root, 'HEAD')
        (self.root / 'report.pdf').write_bytes(pdf('After label'))
        self.save('head pdf')
        self.head = pr.commit(self.root, 'HEAD')
        source = Path(self.temp.name) / 'pdf.json'
        source.write_text(json.dumps(dict(head_sha=self.head, items=[dict(
            path='report.pdf', kind='pdf-page', page=1, version=version,
            quote=quote, note='Fixture PDF, generated for this test.')
            for version, quote in [('base', 'Before label'), ('head', 'After label')]])))
        result = self.build(source)
        item = next(f for f in result['files'] if f['path'] == 'report.pdf')
        self.assertEqual(item['behavior_status'], 'not-tested')
        self.assertEqual([a['version'] for a in item['attachments']], ['base', 'head'])
        self.assertEqual([a['phase'] for a in item['attachments']], ['BEFORE', 'AFTER'])
        self.assertNotEqual(item['attachments'][0]['pdf_sha256'], item['attachments'][1]['pdf_sha256'])
        self.assertEqual(item['pdf_comparison']['status'], 'different-selected-quotes')
        self.assertEqual(item['pdf_comparison']['before_quote'], 'Before label')
        self.assertEqual(item['pdf_comparison']['after_quote'], 'After label')
        self.assertFalse(item['pdf_comparison']['same_pdf'])
        for visual in item['attachments']:
            self.assertEqual(visual['callout']['style'], 'outlined-labelled-bend')
            self.assertIn(visual['quote'], visual['callout_label'])
            self.assertTrue(visual['pdf_citations'])
            self.assertNotEqual((self.output / visual['image']).read_bytes(),
                                (self.output / visual['original']).read_bytes())

    def test_labelled_arrow_uses_shared_web_style_without_covering_target(self):
        from pr_callout import labeled_callout
        from web_callout import COLORS
        image = Image.new('RGB', (1000, 800), 'white')
        layout = labeled_callout(image, [100, 220, 250, 55], 'AFTER: updated passage')
        self.assertEqual(layout['appearance']['color'], COLORS['orange'])
        self.assertEqual(layout['appearance']['shape'], 'bend')
        self.assertEqual(layout['appearance']['contrast'], '#111111')
        box, target = layout['label_box'], layout['target']
        overlaps = (box['x'] < target['x'] + target['width'] and box['x'] + box['width'] > target['x']
                    and box['y'] < target['y'] + target['height'] and box['y'] + box['height'] > target['y'])
        self.assertFalse(overlaps)

    def test_identical_pdf_passages_are_reported_not_presented_as_a_change(self):
        from pr_callout import pdf_panel, pdf_comparison
        source = Path(self.temp.name) / 'same.png'
        Image.new('RGB', (1000, 800), 'white').save(source)
        panels = []
        for version in ('base', 'head'):
            visual = pdf_panel(source, source, [100, 220, 250, 55], version, 'Unchanged text',
                               Path(self.temp.name), version)
            visual.update(quote='Unchanged text', pdf_sha256='same-fixture-digest')
            panels.append(visual)
        result = pdf_comparison(*panels, Path(self.temp.name), 'comparison')
        self.assertEqual(result['status'], 'same-selected-quote')
        self.assertTrue(result['same_pdf'])

    def test_pdf_quote_must_exist(self):
        try:
            import pymupdf as fitz
        except ImportError:
            self.skipTest('Optional PyMuPDF required')
        with fitz.open() as doc:
            doc.new_page().insert_text((80, 120), 'Actual label')
            doc.save(Path(self.temp.name) / 'related.pdf')
        source = Path(self.temp.name) / 'pdf.json'
        source.write_text(json.dumps(dict(head_sha=self.head, items=[dict(
            path='before.py', kind='pdf-page', pdf='related.pdf', page=1,
            quote='Invented label', note='Must fail, not guess a location.')])) )
        with self.assertRaises(ValueError):
            self.build(source)

    def test_default_curates_images_but_retains_every_diff(self):
        (self.root / 'README.md').write_text('Documentation line\n' * 2000)
        self.save('large documentation change')
        result = self.build()
        self.assertLessEqual(sum(len(f['code_images']) for f in result['files']), 3)
        doc = next(f for f in result['files'] if f['path'] == 'README.md')
        self.assertEqual(doc['code_images'], [])
        for item in result['files']:
            self.assertTrue((self.output / item['patch_file']).exists())
            self.assertTrue(item['code_citations'])
        self.assertIn('ATAM-informed', (self.output / 'index.html').read_text())
        self.assertIn('Complete changed-file inventory', (self.output / 'draft.md').read_text())
        self.assertEqual(result['status'], 'ready')

    def test_assessment_happens_before_image_rendering(self):
        from pr_triage import fallback, render_preview
        order = []
        def assess(files, head):
            order.append('assess')
            self.assertTrue((self.output / 'draft.md').exists())
            self.assertEqual(json.loads((self.output / 'manifest.json').read_text())['status'], 'planning')
            return fallback(files)
        def render(*args, **kwargs):
            order.append('render')
            return render_preview(*args, **kwargs)
        with patch('pr_triage.render_preview', side_effect=render):
            pr.build(self.root, self.base, 'HEAD', self.output, assessor=assess)
        self.assertEqual(order[0], 'assess')
        self.assertIn('render', order)

    def test_zero_budget_is_a_complete_text_review(self):
        result = pr.build(self.root, self.base, 'HEAD', self.output, max_code_previews=0)
        self.assertFalse(any(f['code_images'] for f in result['files']))
        self.assertTrue(result['walkthrough_citations'])
        self.assertTrue((self.output / 'draft.md').is_file())
        self.assertEqual(result['status'], 'ready')

    def test_report_batches_provenance_and_reports_each_stage(self):
        messages = []
        with patch('evidence_index.origin', return_value={'agent':'test'}) as origin:
            result = pr.build(self.root, self.base, 'HEAD', self.output, progress=messages.append)
        self.assertEqual(origin.call_count, 1)
        self.assertTrue(any('Reading Git metadata' in m for m in messages))
        for item in result['files']:
            self.assertTrue(any('Recording full diff: ' + item['path'] in m for m in messages))
        self.assertTrue(any('Saving code page' in m for m in messages))
        self.assertTrue(any('Building terminal collection' in m for m in messages))

    def test_ctrl_c_is_clean_and_does_not_publish(self):
        from io import StringIO
        with patch.object(pr, 'build', side_effect=KeyboardInterrupt), patch('sys.stderr', new=StringIO()) as err:
            code = pr.main(['--repo', str(self.root), '--base', self.base, '--output', str(self.output), '--no-agent'])
        self.assertEqual(code, 130)
        self.assertIn('Cancelled', err.getvalue())
        self.assertIn('Nothing was pushed', err.getvalue())
        self.assertNotIn('Traceback', err.getvalue())

    def test_agent_timeout_keeps_a_usable_local_draft(self):
        with patch('git_diff.explain', side_effect=subprocess.TimeoutExpired('agent', 1)):
            code = pr.main(['--repo', str(self.root), '--base', self.base,
                            '--output', str(self.output), '--agent-timeout', '1'])
        self.assertEqual(code, 0)
        self.assertTrue((self.output / 'draft.md').is_file())
        manifest = json.loads((self.output / 'manifest.json').read_text())
        self.assertIn('fallback', manifest['draft_author'])
        self.assertIn('unavailable', manifest['triage']['warning'])

    def test_interrupting_agent_keeps_offline_report(self):
        from io import StringIO
        with patch('git_diff.explain', side_effect=KeyboardInterrupt), patch('sys.stderr', new=StringIO()) as err:
            code = pr.main(['--repo', str(self.root), '--base', self.base, '--output', str(self.output)])
        self.assertEqual(code, 130)
        self.assertTrue((self.output / 'draft.md').is_file())
        self.assertIn('Preliminary planning draft retained', err.getvalue())
        self.assertEqual(json.loads((self.output / 'manifest.json').read_text())['status'], 'planning')

    def test_terminal_default_prepares_draft_without_publishing(self):
        import pr_publish
        with patch.object(pr_publish, 'publish') as publish:
            self.assertEqual(pr.main(['--repo', str(self.root), '--base', self.base, '--no-agent']), 0)
        publish.assert_not_called()
        report = next((self.root / 'pageguide-output').glob('pr-*'))
        self.assertTrue((report / 'draft.md').is_file())
        self.assertIn('not published', (report / 'index.html').read_text())
        self.assertEqual(pr.commit(self.root, 'HEAD'), self.head)

    def test_terminal_agent_only_authors_local_draft(self):
        from pr_triage import fallback
        plan = fallback(pr.changes(self.root, self.base, self.head))
        plan['overview'] = '## What changed\nExplain the diff.\n## Setup\nNo setup change.'
        with patch('git_diff.explain', return_value=json.dumps(plan)) as explain:
            self.assertEqual(pr.main(['--repo', str(self.root), '--base', self.base,
                                     '--output', str(self.output)]), 0)
        explain.assert_called_once()
        self.assertIn('Explain the diff', (self.output / 'draft.md').read_text())
        self.assertIn('do not', explain.call_args.kwargs['system_prompt'].lower())

    def test_paginated_code(self):
        images = pr.code_images('+line\n' * 100, Path(self.temp.name), 'pages')
        self.assertEqual(len(images), 3)


if __name__ == '__main__':
    unittest.main()

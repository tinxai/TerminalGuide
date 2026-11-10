"""ATAM-informed selection: grounded judgments, bounded previews and honest gaps."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'))
import pr_triage as triage

HEAD = 'a' * 40


def file(path='app.py', text='return persist(report)'):
    return dict(path=path, patch='diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-return report\n+' + text + '\n')


def group(key='storage', path='app.py', quote='return persist(report)', risk='high'):
    return dict(id=key, title='Persist reports', explanation='Route report saves through persistence.',
        files=[path], quality_attributes=['reliability'], technical_risk=risk,
        risk_rationale='The save path now crosses a persistent-store boundary; failure behavior needs review.',
        scenario={'stimulus':'save a report','response':'persist the report','response_measure':'unknown'},
        evidence=[dict(path=path, quote=quote)], evidence_types=['code'], requirement_ids=[])


class TriageTests(unittest.TestCase):
    def test_unknown_business_importance_is_not_invented_by_model(self):
        raw = group()
        raw['business_importance'] = 'high'
        plan = triage.validate({'groups':[raw]}, [file()], HEAD)
        self.assertEqual(plan['groups'][0]['business_importance'], 'unknown')
        self.assertIn('Unknown', plan['groups'][0]['importance_basis'][0])
        self.assertIn('Not a full ATAM', plan['framework']['scope'])

    def test_only_explicit_requirements_set_business_importance(self):
        raw = group()
        raw['requirement_ids'] = ['R1']
        reqs = {'R1':dict(text='Reports must survive a process restart.', importance='high')}
        plan = triage.validate({'groups':[raw]}, [file()], HEAD, reqs)
        self.assertEqual(plan['groups'][0]['business_importance'], 'high')
        self.assertEqual(plan['groups'][0]['importance_basis'], [reqs['R1']['text']])
        raw['requirement_ids'] = ['invented']
        with self.assertRaises(ValueError):
            triage.validate({'groups':[raw]}, [file()], HEAD, reqs)

    def test_source_quotes_paths_and_commit_are_checked(self):
        for field, value in [('files',['unknown.py']), ('evidence',[{'path':'app.py','quote':'invented()'}])]:
            raw = group()
            raw[field] = value
            with self.assertRaises(ValueError):
                triage.validate({'groups':[raw]}, [file()], HEAD)
        with self.assertRaisesRegex(ValueError, 'Stale triage'):
            triage.validate({'head_sha':'b'*40,'groups':[group()]}, [file()], HEAD, explicit=True)

    def test_high_importance_high_risk_comes_first_without_weighted_score(self):
        low, high = group('low', risk='low'), group('critical')
        high['requirement_ids'] = ['R1']
        plan = triage.validate({'groups':[low,high]}, [file()], HEAD,
                              {'R1':dict(importance='high',text='Explicit business requirement')})
        self.assertEqual(plan['groups'][0]['id'], 'critical')
        self.assertIn('No weighted score', plan['ranking'])

    def test_preview_budget_never_hides_other_assessed_groups(self):
        files = [file(f'service{i}.py') for i in range(6)]
        groups = [group(f'g{i}', item['path']) for i,item in enumerate(files)]
        plan = triage.validate({'groups':groups}, files, HEAD)
        selected = triage.select(plan, files, [], 3)
        self.assertEqual(len(selected), 3)
        self.assertEqual(len(plan['groups']), 6)
        self.assertIn('No additional code image', plan['groups'][4]['selection_reason'])
        triage.select(plan, files, [], 0)
        self.assertEqual(plan['selected_code_files'], [])

    def test_related_edits_are_one_outcome_not_one_image_per_file(self):
        files = [file('service.py'),file('database.py'),file('test_service.py')]
        raw = group(path='service.py')
        raw['files'] = [f['path'] for f in files]
        raw['evidence'] = [dict(path=f['path'],quote='return persist(report)') for f in files]
        plan = triage.validate({'groups':[raw]}, files, HEAD)
        self.assertEqual(len(triage.select(plan, files, [], 3)), 1)

    def test_docs_binary_and_formatting_get_no_code_images(self):
        files = [file('README.md'),file('config.json'),dict(path='image.png',patch='Binary files a and b differ'),
                 dict(path='format.py',patch='@@ -1 +1 @@\n-answer=1\n+answer = 1\n')]
        plan = triage.validate(triage.fallback(files), files, HEAD)
        self.assertEqual(triage.select(plan, files, [], 3), {})
        self.assertEqual(set(plan['ungrouped_files']), {f['path'] for f in files})

    def test_binary_notice_string_inside_code_is_not_binary_metadata(self):
        item = file(text='notice = "Binary files a and b differ"')
        self.assertTrue(triage.code_file(item))

    def test_whitespace_inside_strings_or_python_indentation_is_not_dismissed(self):
        literal = dict(path='app.py',patch='@@ -1 +1 @@\n-label = "a b"\n+label = "ab"\n')
        scope = dict(path='app.py',patch='@@ -1 +1 @@\n    return 1\n+        return 1\n')
        self.assertTrue(triage.code_file(literal))
        self.assertTrue(triage.code_file(scope))

    def test_explicit_diagram_or_ui_is_preserved_instead_of_redundant_code(self):
        plan = triage.validate({'groups':[group()]}, [file()], HEAD)
        selected = triage.select(plan, [file()], [{'path':'app.py','kind':'diagram'}])
        self.assertFalse(selected)
        self.assertEqual(plan['groups'][0]['available_visuals'], ['diagram'])

    def test_missing_visual_is_reported_not_fabricated(self):
        raw = group()
        raw['evidence_types'] = ['diagram','ui']
        plan = triage.validate({'groups':[raw]}, [file()], HEAD)
        self.assertEqual(triage.select(plan, [file()], []), {})
        self.assertEqual(plan['groups'][0]['missing_visuals'], ['diagram','ui'])
        self.assertIn('do not fabricate', plan['groups'][0]['selection_reason'])

    def test_bad_structures_fail_cleanly(self):
        for update in ({'id':[]}, {'files':[{}]}, {'requirement_ids':[{}]}):
            raw = group()
            raw.update(update)
            with self.assertRaises(ValueError):
                triage.validate({'groups':[raw]}, [file()], HEAD)


class PreviewCacheTests(unittest.TestCase):
    def setUp(self):
        try:
            import PIL
        except ImportError:
            self.skipTest('Pillow required')
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cache = patch.dict(os.environ, XDG_CACHE_HOME=str(self.root / 'cache'))
        self.cache.start()
        self.addCleanup(self.cache.stop)

    def render(self, folder, item=None, note='Selected change', refresh=False):
        output = self.root / folder
        output.mkdir()
        return triage.render_preview(item or file(), output, 'change-001', ['app.py'],
                                     'persist(report)', note, refresh=refresh)

    def test_unchanged_code_pixels_are_reused_but_changed_notes_invalidate(self):
        from pr_render import code_images
        with patch('pr_render.code_images', wraps=code_images) as render:
            first, hit = self.render('one')
            self.assertFalse(hit)
            second, hit = self.render('two')
            self.assertTrue(hit)
            self.assertEqual(render.call_count, 1)
            self.assertEqual((self.root/'one'/first[0]).read_bytes(), (self.root/'two'/second[0]).read_bytes())
            self.render('three', note='A changed explanation')
            self.assertEqual(render.call_count, 2)
            self.render('four', refresh=True)
            self.assertEqual(render.call_count, 3)

    def test_large_diff_is_one_explicit_focused_excerpt(self):
        from pr_render import code_images
        patch_text = '@@ -0,0 +1,1501 @@\n' + ''.join('+line_' + str(i) + '\n' for i in range(1500)) + '+return persist(report)\n'
        item = dict(path='app.py',patch=patch_text)
        names, hit = self.render('large',item)
        self.assertEqual(len(names), 1)
        self.assertFalse(hit)

    def test_assessment_cache_revalidates_and_keys_requirements_and_commit(self):
        files = [file()]
        calls = []
        def assess():
            calls.append('model')
            return {'groups':[group()]}
        _, hit = triage.cached_assessment(files, HEAD, {}, 'auto', assess)
        self.assertFalse(hit)
        _, hit = triage.cached_assessment(files, HEAD, {}, 'auto', assess)
        self.assertTrue(hit)
        self.assertEqual(len(calls), 1)
        triage.cached_assessment(files, 'b'*40, {}, 'auto', assess)
        self.assertEqual(len(calls), 2)
        triage.cached_assessment(files, HEAD, {'R1':dict(text='Explicit requirement',importance='high')}, 'auto', assess)
        self.assertEqual(len(calls), 3)
        triage.cached_assessment(files, HEAD, {}, 'auto', assess, refresh=True)
        self.assertEqual(len(calls), 4)

    def test_invalid_assessment_is_never_cached(self):
        invalid = group(quote='invented()')
        with self.assertRaises(ValueError):
            triage.cached_assessment([file()], HEAD, {}, 'auto', lambda: {'groups':[invalid]})
        self.assertFalse(list((self.root/'cache').rglob('*.json')))

    def test_corrupt_cached_png_is_not_trusted(self):
        self.render('one')
        cached = next((self.root/'cache').rglob('preview.png'))
        cached.write_bytes(b'not a PNG')
        _, hit = self.render('two')
        self.assertFalse(hit)


if __name__ == '__main__':
    unittest.main()

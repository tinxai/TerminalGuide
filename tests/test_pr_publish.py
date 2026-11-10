"""Publication approval and GitHub behavior, with all network calls stubbed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'))
import pr_publish as pub


class PRPublishTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'repo'
        self.root.mkdir()
        self.report = Path(self.temp.name) / 'report'
        self.report.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Test')
        self.git('checkout', '-qb', 'feature')
        (self.root / 'app.py').write_text('answer = 2\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'feature')
        self.head = self.git('rev-parse', 'HEAD')
        self.git('remote', 'add', 'origin', 'git@github.com:example/project.git')
        (self.report / 'change-001.diff').write_text('+answer = 2\n')
        self.manifest = dict(repo=str(self.root), head_sha=self.head, files=[dict(
            path='app.py', patch_file='change-001.diff', code_images=[], attachments=[])])
        self.save_manifest()
        (self.report / 'draft.md').write_text('# Reviewed feature\n[Diff](change-001.diff)\n')
        self.pushes = []

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], stderr=subprocess.STDOUT).decode().strip()

    def save_manifest(self):
        (self.report / 'manifest.json').write_text(json.dumps(self.manifest))

    def fake_run(self, command, cwd=None, payload=None):
        if command[:3] == ['gh', 'auth', 'status']:
            return 'authenticated'
        if 'push' in command:
            self.pushes.append(command)
            return ''
        return self.real_run(command, cwd, payload)

    def test_no_approval_performs_no_commands_or_uploads(self):
        with patch.object(pub, 'run') as run, patch.object(pub, 'gh') as gh:
            with self.assertRaisesRegex(ValueError, '--approve'):
                pub.publish(self.report)
        run.assert_not_called()
        gh.assert_not_called()

    def test_unfinished_assessment_cannot_be_published_even_with_approval(self):
        self.manifest['status'] = 'planning'
        self.save_manifest()
        with patch.object(pub, 'run') as run, patch.object(pub, 'gh') as gh:
            with self.assertRaisesRegex(ValueError, 'planning/incomplete'):
                pub.publish(self.report, approve=True)
        run.assert_not_called()
        gh.assert_not_called()

    def test_stale_head_rejected_before_network(self):
        self.manifest['head_sha'] = '0' * 40
        self.save_manifest()
        with patch.object(pub, 'gh') as gh:
            with self.assertRaisesRegex(ValueError, 'Stale draft'):
                pub.publish(self.report, approve=True)
        gh.assert_not_called()

    def test_dirty_tracked_source_rejected(self):
        (self.root / 'app.py').write_text('not committed\n')
        with self.assertRaisesRegex(ValueError, 'Commit tracked'):
            pub.publish(self.report, approve=True)

    def test_artifacts_cannot_escape_report_or_follow_symlinks(self):
        self.manifest['files'][0]['patch_file'] = '../secret.diff'
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            pub.artifacts(self.report, self.manifest)
        self.manifest['files'][0]['patch_file'] = 'change-001.diff'
        (self.report / 'change-001.diff').unlink()
        (self.report / 'change-001.diff').symlink_to(self.root / 'app.py')
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            pub.artifacts(self.report, self.manifest)

    def test_create_uses_reviewed_body_and_uploads_separate_branch(self):
        self.real_run = pub.run
        with patch.object(pub, 'run', side_effect=self.fake_run), \
                patch.object(pub, 'gh', side_effect=[[], {'html_url':'https://github.com/example/project/pull/1'}]) as gh:
            result = pub.publish(self.report, title='Feature', approve=True)
        self.assertEqual(result['pr_url'], 'https://github.com/example/project/pull/1')
        self.assertEqual(len(self.pushes), 2)
        self.assertIn('pageguide/evidence/', self.pushes[1][-1])
        self.assertNotIn('--force', ' '.join(' '.join(c) for c in self.pushes))
        payload = gh.call_args.args[2]
        self.assertIn('Reviewed feature', payload['body'])
        self.assertIn('/blob/' + result['evidence_commit'] + '/change-001.diff', payload['body'])
        self.assertEqual(payload['title'], 'Feature')
        self.assertEqual(self.git('branch', '--show-current'), 'feature')

    def test_update_preserves_human_prose_and_reuses_uploads(self):
        self.real_run = pub.run
        responses = [[{'number':1}], {'body':'Human introduction'}, {'html_url':'https://github.com/example/project/pull/1'}]
        with patch.object(pub, 'run', side_effect=self.fake_run), patch.object(pub, 'gh', side_effect=responses) as gh:
            result = pub.publish(self.report, approve=True)
        self.assertIn('Human introduction', gh.call_args.args[2]['body'])
        self.pushes.clear()
        responses = [[{'number':1}], {'body':'Human introduction\n' + pub.START + '\nold\n' + pub.END},
                     {'html_url':result['pr_url']}]
        with patch.object(pub, 'run', side_effect=self.fake_run), patch.object(pub, 'gh', side_effect=responses) as gh:
            pub.publish(self.report, approve=True)
        self.assertEqual(len(self.pushes), 1)  # feature push only, no duplicate evidence branch
        self.assertEqual(gh.call_args.args[2]['body'].count(pub.START), 1)
        self.assertNotIn('\nold\n', gh.call_args.args[2]['body'])

    def test_preserve_and_replace_managed_sections(self):
        existing = 'Human intro\n' + pub.START + '\nold\n' + pub.END + '\nHuman footer'
        updated = pub.merge_body(existing, 'new')
        self.assertIn('Human intro', updated)
        self.assertIn('Human footer', updated)
        self.assertNotIn('\nold\n', updated)
        self.assertNotIn('Human intro', pub.merge_body(existing, 'new', replace=True))

    def test_cli_publish_without_approval_is_local_only(self):
        with patch.object(pub, 'run') as run:
            self.assertEqual(pub.main([str(self.report)]), 1)
        run.assert_not_called()


if __name__ == '__main__':
    unittest.main()

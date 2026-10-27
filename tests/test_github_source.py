"""GitHub source parsing, mirroring and line-addressable workspace links."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import github_source as gh


class GithubParseTests(unittest.TestCase):
    def test_repository_blob_tree_and_raw_urls(self):
        repo = gh.parse_github_url('https://github.com/acme/widget')
        self.assertEqual((repo['owner'], repo['repo'], repo['kind'], repo['ref']),
                         ('acme', 'widget', 'repo', None))
        blob = gh.parse_github_url(
            'https://github.com/acme/widget/blob/main/src/app.py#L12-L18')
        self.assertEqual((blob['kind'], blob['ref'], blob['path']),
                         ('blob', 'main', 'src/app.py'))
        self.assertEqual(blob['line'], dict(start_line=12, end_line=18))
        tree = gh.parse_github_url('https://github.com/acme/widget/tree/dev/pkg')
        self.assertEqual((tree['kind'], tree['ref'], tree['path']), ('tree', 'dev', 'pkg'))
        raw = gh.parse_github_url(
            'https://raw.githubusercontent.com/acme/widget/main/src/app.py')
        self.assertEqual((raw['kind'], raw['ref'], raw['path']),
                         ('blob', 'main', 'src/app.py'))
        one = gh.parse_github_url('https://github.com/acme/widget/blob/main/app.py#L7')
        self.assertEqual(one['line'], dict(start_line=7, end_line=7))

    def test_rejects_non_github_credentials_and_unsupported_actions(self):
        for url in ('https://example.com/acme/widget',
                    'https://user:pass@github.com/acme/widget',
                    'ftp://github.com/acme/widget',
                    'https://github.com/acme',
                    'https://github.com/acme/widget/issues'):
            with self.subTest(url=url), self.assertRaises(gh.GitHubError):
                gh.parse_github_url(url)

    def test_relative_paths_reject_traversal(self):
        with self.assertRaises(gh.GitHubError):
            gh._relative_path('../secret.py', 'blob')
        with self.assertRaises(gh.GitHubError):
            gh._relative_path('/etc/passwd', 'blob')
        self.assertEqual(gh._relative_path('src/app.py', 'blob'), 'src/app.py')


class GithubFetchTests(unittest.TestCase):
    def setUp(self):
        self.commit = 'a' * 40

    def test_blob_uses_immutable_commit_url_and_line_hint(self):
        url = 'https://github.com/acme/widget/blob/main/src/app.py#L3-L5'
        with patch.object(gh, '_repo_meta', return_value=dict(default_branch='main', html_url='https://github.com/acme/widget')), \
             patch.object(gh, '_resolve_commit', return_value=self.commit), \
             patch.object(gh, '_fetch_file', return_value='line1\nline2\nline3\n'):
            result = gh.fetch(url)
        self.assertEqual(result['commit'], self.commit)
        self.assertEqual(result['files'][0]['source_url'],
                         f'https://github.com/acme/widget/blob/{self.commit}/src/app.py')
        self.assertEqual(result['line'], dict(start_line=3, end_line=5))

    def test_tree_filters_vendored_and_binary_files(self):
        paths = ['src/app.py', 'src/utils.js', 'node_modules/pkg/index.js',
                 'assets/logo.png', 'README.md']
        sources = {
            'src/app.py': 'print("hi")\n',
            'src/utils.js': 'export const x = 1\n',
            'README.md': '# Widget\n',
        }
        with patch.object(gh, '_repo_meta', return_value=dict(default_branch='main', html_url='https://github.com/acme/widget')), \
             patch.object(gh, '_resolve_commit', return_value=self.commit), \
             patch.object(gh, '_tree_files', return_value=(paths, False)), \
             patch.object(gh, '_fetch_file', side_effect=lambda o, r, c, p: sources[p]):
            result = gh.fetch('https://github.com/acme/widget/tree/main')
        self.assertEqual([item['path'] for item in result['files']],
                         ['README.md', 'src/app.py', 'src/utils.js'])

    def test_include_glob_and_file_limit(self):
        with patch.object(gh, '_repo_meta', return_value=dict(default_branch='main', html_url='https://github.com/acme/widget')), \
             patch.object(gh, '_resolve_commit', return_value=self.commit), \
             patch.object(gh, '_tree_files', return_value=(['a.py', 'b.js', 'c.py'], False)), \
             patch.object(gh, '_fetch_file', return_value='x = 1\n'):
            result = gh.fetch('https://github.com/acme/widget/tree/main', include=['*.py'])
        self.assertEqual([item['path'] for item in result['files']], ['a.py', 'c.py'])
        with patch.object(gh, '_repo_meta', return_value=dict(default_branch='main', html_url='https://github.com/acme/widget')), \
             patch.object(gh, '_resolve_commit', return_value=self.commit), \
             patch.object(gh, '_tree_files', return_value=(['a.py', 'b.js'], False)), \
             patch.object(gh, '_fetch_file', return_value='x = 1\n'), \
             self.assertRaises(gh.GitHubError):
            gh.fetch('https://github.com/acme/widget/tree/main', include=['*.py'], max_files=0)

    def test_truncated_tree_is_reported(self):
        with patch.object(gh, '_repo_meta', return_value=dict(default_branch='main', html_url='https://github.com/acme/widget')), \
             patch.object(gh, '_resolve_commit', return_value=self.commit), \
             patch.object(gh, '_tree_files', return_value=(['a.py'], True)):
            with self.assertRaises(gh.GitHubError):
                gh.fetch('https://github.com/acme/widget/tree/main')

    def test_write_mirror_writes_sources_and_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(gh, 'fetch', return_value=dict(
                    kind='github-source', version=1, owner='acme', repo='widget',
                    ref='main', commit=self.commit, url='https://github.com/acme/widget',
                    requested_url='https://github.com/acme/widget', line=None,
                    files=[dict(path='src/app.py', source='print("hi")\n',
                                bytes=12, lines=1,
                                source_url=f'https://github.com/acme/widget/blob/{self.commit}/src/app.py',
                                raw_url='https://raw.githubusercontent.com/example')])):
                result = gh.write_mirror('https://github.com/acme/widget', tmp)
            self.assertEqual((Path(tmp) / 'sources/src/app.py').read_text(), 'print("hi")\n')
            metadata = json.loads((Path(tmp) / 'github.json').read_text())
            self.assertEqual(metadata['commit'], self.commit)
            self.assertNotIn('source', metadata['files'][0])
            self.assertIn('source_url', result['files'][0])
            self.assertFalse((Path(tmp) / gh.MIRROR_MARKER).exists())

    def test_cleanup_removes_only_a_fetch_created_mirror(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp) / 'github-run'
            result = dict(
                kind='github-source', version=1, owner='acme', repo='widget',
                ref='main', commit=self.commit, url='https://github.com/acme/widget',
                requested_url='https://github.com/acme/widget', line=None,
                files=[dict(path='src/app.py', source='print("hi")\n', bytes=12, lines=1,
                            source_url=f'https://github.com/acme/widget/blob/{self.commit}/src/app.py',
                            raw_url='https://raw.githubusercontent.com/example')])
            with patch.object(gh, 'fetch', return_value=result):
                gh.write_mirror(result['requested_url'], task)
            manifest = task / 'workspace.json'
            manifest.write_text(json.dumps(dict(root='sources')), encoding='utf-8')
            self.assertTrue((task / gh.MIRROR_MARKER).is_file())
            self.assertEqual(gh.cleanup_workspace_mirror(manifest), task.resolve())
            self.assertFalse(task.exists())

    def test_cleanup_refuses_preexisting_or_mismatched_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            task = Path(tmp)
            (task / 'sources').mkdir()
            metadata = dict(kind='github-source', commit=self.commit,
                            requested_url='https://github.com/acme/widget')
            (task / 'github.json').write_text(json.dumps(metadata), encoding='utf-8')
            manifest = task / 'workspace.json'
            manifest.write_text(json.dumps(dict(root='sources')), encoding='utf-8')
            with self.assertRaises(gh.GitHubError):
                gh.cleanup_workspace_mirror(manifest)
            self.assertTrue(task.exists())
            (task / gh.MIRROR_MARKER).write_text(json.dumps(dict(
                kind='pageguide-github-mirror', commit='wrong',
                requested_url=metadata['requested_url'])), encoding='utf-8')
            with self.assertRaises(gh.GitHubError):
                gh.cleanup_workspace_mirror(manifest)
            self.assertTrue(task.exists())


if __name__ == '__main__':
    unittest.main()

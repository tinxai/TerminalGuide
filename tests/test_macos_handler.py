import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import herdr_integration as integration
import macos_handler
import open_viewer

ID = 'ab' * 16


class LinkSchemeTests(unittest.TestCase):
    def test_both_schemes_parse_to_the_same_snapshot_and_index(self):
        for url in (f'https://pageguide.invalid/evidence/{ID}/3', f'pageguide://evidence/{ID}/3'):
            self.assertEqual(integration.parse_url(url), (ID, 2))
        with self.assertRaises(ValueError):
            integration.parse_url(f'pageguide://other/{ID}/3')

    def prefix(self, env, helper=True, platform='darwin'):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, env, clear=True), \
                patch('pathlib.Path.home', return_value=Path(home)), patch.object(integration.sys, 'platform', platform):
            if helper:
                (Path(home) / 'Applications/PageGuide Link Handler.app').mkdir(parents=True)
            return integration.link_prefix()

    def test_https_everywhere_except_iterm_with_the_helper_app(self):
        https, custom = 'https://pageguide.invalid/evidence', 'pageguide://evidence'
        self.assertEqual(self.prefix({'HERDR_ENV': '1'}), https)
        self.assertEqual(self.prefix({'HERDR_ENV': '1', 'TERM_PROGRAM': 'iTerm.app'}), https)
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'WezTerm'}), https)
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'Apple_Terminal'}), https)
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'iTerm.app'}), custom)
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'tmux', 'LC_TERMINAL': 'iTerm2'}), custom)
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'iTerm.app'}, helper=False), https)
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'iTerm.app'}, platform='linux'), https)

    def test_environment_override_wins_in_any_terminal(self):
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'iTerm.app', 'PAGEGUIDE_LINK_SCHEME': 'https'}),
                         'https://pageguide.invalid/evidence')
        self.assertEqual(self.prefix({'TERM_PROGRAM': 'WezTerm', 'PAGEGUIDE_LINK_SCHEME': 'pageguide'}),
                         'pageguide://evidence')

    def test_scheme_setting_file_round_trip(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {'HOME': home}, clear=True), \
                patch('pathlib.Path.home', return_value=Path(home)):
            macos_handler.set_link_scheme('pageguide')
            self.assertEqual(integration.link_prefix(), 'pageguide://evidence')
            macos_handler.set_link_scheme('https')
            self.assertEqual(integration.link_prefix(), 'https://pageguide.invalid/evidence')
            macos_handler.set_link_scheme('auto')
            self.assertFalse((Path(home) / '.config/pageguide/link-scheme').exists())

    def test_open_command_finds_a_pageguide_link(self):
        self.assertEqual(open_viewer.find_url(f'[1](pageguide://evidence/{ID}/2)'), f'pageguide://evidence/{ID}/2')


class HandlerAppTests(unittest.TestCase):
    def test_applescript_string_escapes_quotes_and_backslashes(self):
        self.assertEqual(macos_handler.applescript_string('a"b\\c'), '"a\\"b\\\\c"')

    def test_source_quotes_paths_and_the_link(self):
        source = macos_handler.applescript_source('/opt/my python/bin/python', '/x/it\'s/pageguide.py')
        self.assertIn('quoted form of theURL', source)
        self.assertIn("'/opt/my python/bin/python'", source)
        self.assertIn('on open location theURL', source)
        # The iTerm part is run as text so the script compiles on a Mac without iTerm2.
        self.assertIn('run script itermScript', source)
        self.assertIn('/Applications/iTerm.app', source)
        self.assertIn('$HOME/Applications/iTerm.app', source)
        self.assertNotIn('\n\t\t\ttell application "iTerm"', source)

    def test_plist_registers_the_scheme(self):
        info = macos_handler.patch_plist({'CFBundleName': 'x'})
        self.assertEqual(info['CFBundleURLTypes'][0]['CFBundleURLSchemes'], ['pageguide'])
        self.assertTrue(info['LSUIElement'])

    @unittest.skipUnless(sys.platform == 'darwin' and shutil.which('osacompile'), 'needs macOS osacompile')
    def test_generated_applescript_compiles(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'h.applescript'
            source.write_text(macos_handler.applescript_source('/usr/bin/python3', "/tmp/it's here/pageguide.py"),
                              encoding='utf-8')
            result = subprocess.run(['osacompile', '-o', str(Path(temp) / 'h.scpt'), str(source)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_remove_refuses_an_unmanaged_app(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp) / 'Other.app'
            app.mkdir()
            with self.assertRaises(ValueError):
                macos_handler.remove_app(app)
            self.assertTrue(app.exists())


if __name__ == '__main__':
    unittest.main()

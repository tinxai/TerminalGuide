"""Adding and removing the WezTerm handler without damaging the user's config."""
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import wezterm_setup as wz

CONFIG = """local wezterm = require 'wezterm'
local config = wezterm.config_builder()
config.font_size = 13
return config -- end
"""


class WezTermSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.config = self.home / '.wezterm.lua'

    def test_inserts_above_the_final_return_and_keeps_a_backup(self):
        self.config.write_text(CONFIG)
        status, path, saved = wz.install(self.config)
        text = self.config.read_text()
        self.assertEqual(status, 'added')
        self.assertEqual(saved.read_text(), CONFIG)
        self.assertLess(text.index(wz.BEGIN), text.index(wz.END))
        self.assertLess(text.index(wz.END), text.rindex('return config'))
        self.assertTrue(text.rstrip().endswith('return config -- end'))
        self.assertIn("wezterm.on('open-uri'", text)

    def test_running_twice_changes_nothing(self):
        self.config.write_text(CONFIG)
        wz.install(self.config)
        once = self.config.read_text()
        self.assertEqual(wz.install(self.config)[0], 'present')
        self.assertEqual(self.config.read_text(), once)

    def test_updates_an_older_managed_handler_and_keeps_a_backup(self):
        old = wz.STARTER + wz.BEGIN + "\n-- old handler\n" + wz.END + "\n\nreturn config\n"
        self.config.write_text(old)
        status, _, saved = wz.install(self.config)
        self.assertEqual(status, 'updated')
        self.assertEqual(saved.read_text(), old)
        self.assertIn('OpenLinkAtMouseCursor', self.config.read_text())

    def test_a_hand_pasted_handler_counts_as_present(self):
        self.config.write_text(CONFIG.replace('return config', "-- x pageguide%.invalid/evidence/\nreturn config"))
        before = self.config.read_text()
        self.assertEqual(wz.install(self.config)[0], 'present')
        self.assertEqual(self.config.read_text(), before)
        with self.assertRaises(ValueError):
            wz.remove(self.config)  # not ours to delete

    def test_remove_restores_the_original_exactly(self):
        self.config.write_text(CONFIG)
        wz.install(self.config)
        self.assertEqual(wz.remove(self.config)[0], 'removed')
        self.assertEqual(self.config.read_text(), CONFIG)
        self.assertEqual(wz.remove(self.config)[0], 'absent')

    def test_creates_a_working_starter_when_there_is_no_config(self):
        status, path, saved = wz.install(self.config)
        text = self.config.read_text()
        self.assertEqual((status, saved), ('created', None))
        self.assertTrue(text.startswith("local wezterm = require 'wezterm'"))
        self.assertTrue(text.rstrip().endswith('return config'))

    def test_refuses_a_config_without_return_config_and_leaves_it_alone(self):
        self.config.write_text('return { font_size = 12 }\n')
        with self.assertRaises(ValueError):
            wz.install(self.config)
        self.assertEqual(self.config.read_text(), 'return { font_size = 12 }\n')
        self.assertEqual(list(self.home.glob('*.bak*')), [])

    def test_a_symlinked_config_is_written_through(self):
        real = self.home / 'dotfiles' / 'wezterm.lua'
        real.parent.mkdir()
        real.write_text(CONFIG)
        self.config.symlink_to(real)
        wz.install(self.config)
        self.assertTrue(self.config.is_symlink())
        self.assertIn(wz.BEGIN, real.read_text())

    def test_picks_the_config_wezterm_reads(self):
        self.assertEqual(wz.config_path(self.home), self.home / '.wezterm.lua')
        xdg = self.home / '.config/wezterm/wezterm.lua'
        xdg.parent.mkdir(parents=True)
        xdg.write_text(CONFIG)
        self.assertEqual(wz.config_path(self.home), xdg)
        self.config.write_text(CONFIG)
        self.assertEqual(wz.config_path(self.home), self.config)

    def test_a_second_backup_never_overwrites_the_first(self):
        self.config.write_text(CONFIG)
        wz.install(self.config)
        first = (self.home / '.wezterm.lua.bak-pageguide').read_text()
        wz.remove(self.config)
        wz.install(self.config)
        self.assertEqual((self.home / '.wezterm.lua.bak-pageguide').read_text(), first)
        self.assertEqual(len(list(self.home.glob('.wezterm.lua.bak-pageguide*'))), 3)


if __name__ == '__main__':
    unittest.main()

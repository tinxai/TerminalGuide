import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import open_viewer

LINK = 'https://pageguide.invalid/evidence/' + 'a1' * 16 + '/3'


class OpenViewerTests(unittest.TestCase):
    def test_find_url_accepts_markdown_and_rejects_other_links(self):
        self.assertEqual(open_viewer.find_url(f'see [3]({LINK}).'), LINK)
        self.assertIsNone(open_viewer.find_url('https://example.com/evidence/' + 'a1' * 16 + '/3'))
        self.assertIsNone(open_viewer.find_url('https://pageguide.invalid/evidence/short/1'))
        self.assertIsNone(open_viewer.find_url(None))

    def test_popup_command_quotes_the_link_as_one_shell_string(self):
        command = open_viewer.popup_command(LINK)
        self.assertEqual(command[:3], ['tmux', 'display-popup', '-E'])
        self.assertEqual(len(command), 8)
        self.assertIn(LINK, command[-1])
        self.assertIn('open', command[-1].split())

    def test_missing_link_and_empty_clipboard_is_an_error(self):
        with patch.object(open_viewer, 'clipboard_url', return_value=None):
            self.assertEqual(open_viewer.main([]), 2)
        self.assertEqual(open_viewer.main(['not a link']), 2)

    def test_clipboard_link_is_used_when_none_is_given(self):
        with patch.object(open_viewer, 'clipboard_url', return_value=LINK), \
                patch('setup_env.reexec_in_venv'), \
                patch('herdr_integration.main', return_value=0) as show:
            self.assertEqual(open_viewer.main(['--plain']), 0)
        show.assert_called_once_with(['show', LINK, '--plain'])

    def test_popup_outside_tmux_is_refused(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('TMUX', None)
            self.assertEqual(open_viewer.main(['--popup', LINK]), 2)


if __name__ == '__main__':
    unittest.main()


class WrappedLinkTests(unittest.TestCase):
    ID = 'c59b0c44fd934929b4fd2d57fb794b3f'

    def test_a_link_broken_across_lines_is_put_back_together(self):
        for text in (f'(pageguide://evidence/\n   {self.ID}/1)',
                     f'(pageguide://evidence/{self.ID[:12]}\n  {self.ID[12:]}/1)',
                     f'(pageguide://evidence/{self.ID}\n/1)'):
            self.assertEqual(open_viewer.find_url(text), f'pageguide://evidence/{self.ID}/1', text)
        self.assertEqual(open_viewer.find_url(f'https://pageguide.invalid/evidence/\n{self.ID[:16]}/12'),
                         f'https://pageguide.invalid/evidence/{self.ID[:16]}/12')

    def test_short_and_old_long_ids_are_both_links(self):
        self.assertEqual(open_viewer.find_url(f'pageguide://evidence/{self.ID[:16]}/3'),
                         f'pageguide://evidence/{self.ID[:16]}/3')
        self.assertEqual(open_viewer.find_url(f'pageguide://evidence/{self.ID}/3'),
                         f'pageguide://evidence/{self.ID}/3')
        for bad in (f'pageguide://evidence/{self.ID[:15]}/3', 'pageguide://evidence/abc/1', 'pageguide://evidence/xyz'):
            self.assertIsNone(open_viewer.find_url(bad), bad)

    def test_only_the_first_half_of_a_link_counts_as_cut_off(self):
        for text in ('pageguide://evidence/', 'pageguide://evidence/c59b0c44', 'https://pageguide.invalid/evidence/',
                     '(pageguide://evidence/\n'):
            self.assertTrue(open_viewer.cut_off_link(text), text)
        for text in (None, '', 'hello', f'pageguide://evidence/{self.ID}/1', 'https://example.com/evidence/'):
            self.assertFalse(open_viewer.cut_off_link(text), text)

    def test_clicking_a_cut_off_link_opens_the_newest_evidence_and_says_so(self):
        newest = f'pageguide://evidence/{self.ID[:16]}/1'
        with patch.object(open_viewer, 'newest_link', return_value=newest), \
             patch('setup_env.reexec_in_venv'), patch('herdr_integration.main') as show, \
             patch('sys.stderr') as err:
            self.assertEqual(open_viewer.main(['pageguide://evidence/']), show.return_value)
        self.assertEqual(show.call_args[0][0][1], newest)
        self.assertIn('cut off', ''.join(c.args[0] for c in err.write.call_args_list))

    def test_a_cut_off_link_with_no_evidence_at_all_is_a_plain_error(self):
        with patch.object(open_viewer, 'newest_link', return_value=None), patch('sys.stderr'):
            self.assertEqual(open_viewer.main(['pageguide://evidence/']), 2)

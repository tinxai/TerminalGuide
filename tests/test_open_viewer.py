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

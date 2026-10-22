import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import pageguide as pg
import herdr_integration as integration


class HerdrTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {'XDG_STATE_HOME': self.temp.name, 'HERDR_ENV': '1', 'HERDR_BIN_PATH': 'herdr'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.source = Path(self.temp.name) / 'source.txt'
        self.source.write_text('before\noriginal evidence\nafter\n', encoding='utf-8')
        self.doc = pg.make_document(str(self.source))
        self.doc['annotations'] = pg.validate_notes([dict(start_line=2, label='Evidence', note='Explanation', quote='original evidence')], self.doc['lines'])
        self.url = integration.save_snapshot(self.doc)[0]['url']

    def test_snapshot_survives_source_changes_and_has_private_permissions(self):
        self.source.write_text('changed', encoding='utf-8')
        doc, index = integration.load_snapshot(self.url)
        self.assertIn('original evidence', integration.plain_excerpt(doc, index))
        self.assertNotIn('changed', doc['source'])
        snapshot = next(integration.storage_dir().glob('*.json'))
        self.assertEqual(snapshot.stat().st_mode & 0o777, 0o600)

    def test_url_rejects_paths_ports_query_and_other_hosts(self):
        invalid = ['file:///etc/passwd', self.url + '?path=/etc/passwd', self.url + '#fragment',
                   self.url.replace('pageguide.invalid', 'example.com'),
                   self.url.replace('pageguide.invalid', 'pageguide.invalid:80'),
                   self.url.replace('/1', '/0'), self.url.replace('/evidence/', '/evidence/../')]
        for url in invalid:
            with self.subTest(url=url), self.assertRaises(ValueError):
                integration.parse_url(url)

    def test_missing_and_out_of_range_citations(self):
        with self.assertRaisesRegex(ValueError, 'missing'):
            integration.load_snapshot('https://pageguide.invalid/evidence/' + '0' * 32 + '/1')
        with self.assertRaisesRegex(ValueError, 'outside'):
            integration.load_snapshot(self.url[:-1] + '2')

    def test_tampered_snapshot_and_symlink_rejected(self):
        path = next(integration.storage_dir().glob('*.json'))
        doc = json.loads(path.read_text())
        doc['source'] = 'edited'
        path.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError, 'hash'):
            integration.load_snapshot(self.url)
        path.unlink()
        path.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError, 'symbolic'):
            integration.load_snapshot(self.url)

    def test_open_verifies_focus_and_uses_argument_array(self):
        state = subprocess.CompletedProcess([], 0, json.dumps({'result': {'pane': {'focused': True}}}), '')
        opened = subprocess.CompletedProcess([], 0, '{"result":{"type":"plugin_pane_opened"}}', '')
        with patch.object(integration.subprocess, 'run', side_effect=[state, opened]) as run:
            integration.open_overlay(self.url, context={'focused_pane_id': 'w2:pR'})
        self.assertEqual(run.call_args_list[0].args[0], ['herdr', 'pane', 'get', 'w2:pR'])
        command = run.call_args_list[1].args[0]
        self.assertIn('PAGEGUIDE_CITATION=' + self.url, command)
        self.assertNotIn('--target-pane', command)  # Host forbids this for overlays.
        self.assertNotIn('shell', run.call_args_list[1].kwargs)

    def test_wrong_pane_and_outside_herdr_do_not_open(self):
        state = subprocess.CompletedProcess([], 0, json.dumps({'result': {'pane': {'focused': False}}}), '')
        with patch.object(integration.subprocess, 'run', return_value=state) as run:
            with self.assertRaisesRegex(ValueError, 'Focus'):
                integration.open_overlay(self.url, 'w2:pR')
            self.assertEqual(run.call_count, 1)
        with patch.dict(os.environ, {'HERDR_ENV': '0'}), patch.object(integration.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'inside Herdr'):
                integration.open_overlay(self.url, 'w2:pR')
            run.assert_not_called()

    def test_pi_stale_pane_id_falls_back_to_live_focused_pane_in_same_tab(self):
        stale = subprocess.CompletedProcess([], 0, json.dumps({'result': {'pane': {
            'focused': False, 'workspace_id': 'w1', 'tab_id': 't1'}}}), '')
        live = subprocess.CompletedProcess([], 0, json.dumps({'result': {'pane': {
            'focused': True, 'workspace_id': 'w1', 'tab_id': 't1', 'pane_id': 'new-pi'}}}), '')
        opened = subprocess.CompletedProcess([], 0, '{"result":{"type":"plugin_pane_opened"}}', '')
        context = {'clicked_url': self.url, 'focused_pane_id': 'old-pi'}
        with patch.object(integration.subprocess, 'run', side_effect=[stale, live, opened]) as run:
            integration.open_overlay(self.url, target_pane='old-pi', context=context)
        self.assertEqual(run.call_args_list[1].args[0], ['herdr', 'pane', 'current', '--current'])
        self.assertIn('plugin', run.call_args_list[2].args[0])

    def test_stale_pane_fallback_rejects_another_tab(self):
        stale = subprocess.CompletedProcess([], 0, json.dumps({'result': {'pane': {
            'focused': False, 'workspace_id': 'w1', 'tab_id': 't1'}}}), '')
        unrelated = subprocess.CompletedProcess([], 0, json.dumps({'result': {'pane': {
            'focused': True, 'workspace_id': 'w1', 'tab_id': 'other'}}}), '')
        with patch.object(integration.subprocess, 'run', side_effect=[stale, unrelated]) as run:
            with self.assertRaisesRegex(ValueError, 'Focus'):
                integration.open_overlay(self.url, target_pane='old-pi',
                                         context={'clicked_url': self.url})
        self.assertEqual(run.call_count, 2)

    def test_handle_passes_clicked_url_and_context(self):
        context = {'clicked_url': self.url, 'focused_pane_id': 'w2:old'}
        env = {'HERDR_PLUGIN_CONTEXT_JSON': json.dumps(context), 'HERDR_PANE_ID': 'w2:pR'}
        with patch.dict(os.environ, env), patch.object(integration, 'open_overlay') as opened:
            integration.handle_link()
            opened.assert_called_once_with(self.url, target_pane='w2:old', context=context)

    def test_cite_and_plain_cli(self):
        notes = Path(self.temp.name) / 'notes.json'
        notes.write_text(json.dumps(self.doc['annotations']))
        result = subprocess.run([sys.executable, str(SCRIPTS / 'pageguide.py'), 'cite', str(self.source), '--annotations', str(notes), '--json'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        url = json.loads(result.stdout)[0]['url']
        shown = subprocess.run([sys.executable, str(SCRIPTS / 'herdr_integration.py'), 'show', url, '--plain'], capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn('original evidence', shown.stdout)

    def test_multifile_cite_saves_one_snapshot_with_separated_files(self):
        first = Path(self.temp.name) / 'first.py'
        second = Path(self.temp.name) / 'second.toml'
        first.write_text('def first():\n    return 1\n', encoding='utf-8')
        second.write_text('[second]\nenabled = true\n', encoding='utf-8')
        first_notes = Path(self.temp.name) / 'first.json'
        second_notes = Path(self.temp.name) / 'second.json'
        first_notes.write_text(json.dumps([dict(start_line=1, label='First', note='First file', quote='def first():')]))
        second_notes.write_text(json.dumps([dict(start_line=1, label='Second', note='Second file', quote='[second]')]))
        result = subprocess.run([
            sys.executable, str(SCRIPTS / 'pageguide.py'), 'cite', str(first), str(second),
            '--annotations', str(first_notes), '--annotations', str(second_notes), '--json'
        ], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        citations = json.loads(result.stdout)
        self.assertEqual(len(citations), 2)
        doc, _ = integration.load_snapshot(citations[0]['url'])
        self.assertEqual([item['name'] for item in doc['files']], ['first.py', 'second.toml'])
        self.assertEqual(doc['line_map'][2], [1, 1])
        self.assertIn('line_map', doc)

    def test_installed_launcher_can_import_snapshot_helper(self):
        skill, bin_dir = Path(self.temp.name) / 'skill', Path(self.temp.name) / 'bin'
        result = subprocess.run([sys.executable, str(ROOT / 'install.py'), '--skill-dir', str(skill), '--bin-dir', str(bin_dir)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        result = subprocess.run([sys.executable, str(bin_dir / 'pageguide'), 'cite', str(ROOT / 'examples/terminal.log'), '--annotations', str(ROOT / 'examples/annotations.json'), '--json'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 4)

    def test_dashboard_controls_and_narrow_layout(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'].append(dict(doc['annotations'][0], label='Second citation'))
        doc['annotations'][0]['note'] = 'Full explanation ' * 60 + 'FINAL DETAIL'
        class Screen:
            def __init__(self, width, keys):
                self.width, self.frames, self.frame = width, [], []
                self.keys = iter(keys)
            def keypad(self, value): pass
            def getmaxyx(self): return (24, self.width)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return next(self.keys)
        before = json.dumps(doc, sort_keys=True)
        for width in (60, 120):
            keys = [ord('r'), ord('f'), ord('v'), curses.KEY_NPAGE, ord('n'), ord('c'), ord('e'), ord('q')]
            screen = Screen(width, keys)
            with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
                integration.view_terminal(doc, 0)
            if width == 120:
                self.assertIn('ANNOTATIONS', screen.frames[0])
                self.assertIn('①  EVIDENCE', screen.frames[0])
                self.assertIn('◀', screen.frames[0])
            self.assertIn('Reviewed 1', screen.frames[1])
            self.assertIn('Flagged 1', screen.frames[2])
            self.assertIn('[Explanation]', screen.frames[3])
            self.assertIn('FINAL DETAIL', screen.frames[4])
            self.assertIn('[2/2] Second citation', screen.frames[5])
            self.assertIn('CITATIONS', screen.frames[6])
            self.assertIn('original evidence', screen.frames[7])
        self.assertEqual(json.dumps(doc, sort_keys=True), before)

    def test_annotation_source_location_uses_local_multifile_line(self):
        first = Path(self.temp.name) / 'first.py'
        second = Path(self.temp.name) / 'second.py'
        first.write_text('one\ntwo\n', encoding='utf-8')
        second.write_text('alpha\nbeta\n', encoding='utf-8')
        notes = Path(self.temp.name) / 'second-notes.json'
        notes.write_text(json.dumps([dict(start_line=2, label='Beta', note='Second line', quote='beta')]))
        doc = pg.combine_sources([(str(first), None), (str(second), str(notes))])
        self.assertEqual(integration.annotation_source_location(doc, 0), (str(second), 2))

    def test_open_annotation_in_ide_uses_configured_command_without_shell(self):
        doc, _ = integration.load_snapshot(self.url)
        with patch.dict(os.environ, {'PAGEGUIDE_IDE': 'my-ide --line {line} {file}'}), \
                patch.object(integration.subprocess, 'Popen') as opened:
            path, line = integration.open_annotation_in_ide(doc, 0)
        self.assertEqual((path, line), (self.source.resolve(), 2))
        command = opened.call_args.args[0]
        self.assertEqual(command, ['my-ide', '--line', '2', str(self.source.resolve())])
        self.assertNotIn('shell', opened.call_args.kwargs)

    def test_clipboard_text_uses_exact_saved_evidence(self):
        doc, _ = integration.load_snapshot(self.url)
        copied = integration.annotation_copy_text(doc, 0)
        self.assertIn('[1] Evidence', copied)
        self.assertIn('Explanation', copied)
        self.assertIn('original evidence', copied)
        self.assertNotIn('before', copied)

    def test_mouse_wheel_supports_macos_button_five_bits(self):
        class MacCurses:
            BUTTON4_PRESSED = 1 << 19
            BUTTON4_CLICKED = 1 << 20
            REPORT_MOUSE_POSITION = 1 << 27
        self.assertEqual(integration.mouse_wheel_delta(1 << 19, MacCurses), -3)
        self.assertEqual(integration.mouse_wheel_delta(1 << 24, MacCurses), 3)
        self.assertEqual(integration.mouse_wheel_delta(1 << 25, MacCurses), 3)
        self.assertEqual(integration.mouse_wheel_delta(1 << 26, MacCurses), 3)
        self.assertEqual(integration.mouse_wheel_delta(0, MacCurses), 0)
        # Real tmux wheel-down: BUTTON5_PRESSED or'd with REPORT_MOUSE_POSITION.
        self.assertEqual(integration.mouse_wheel_delta(0x0a000000, MacCurses), 3)
        # A bare position report (no button) must not scroll.
        self.assertEqual(integration.mouse_wheel_delta(1 << 27, MacCurses), 0)
        # A wheel-up report that also carries the position bit still scrolls up.
        self.assertEqual(integration.mouse_wheel_delta((1 << 19) | (1 << 27), MacCurses), -3)

    def test_citation_index_arrows_select_evidence_and_return_to_source(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'].append(dict(doc['annotations'][0], label='Second citation'))
        class Screen:
            def __init__(self): self.frames, self.frame = [], []
            def keypad(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0)
        screen = Screen()
        screen.keys = [ord('c'), curses.KEY_DOWN, curses.KEY_UP, curses.KEY_RIGHT, ord('q')]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        self.assertIn('[CITATIONS]', screen.frames[1])
        self.assertIn('[ ↑ ] [ ↓ ] evidence', screen.frames[1])
        self.assertIn('[2/2] Second citation', screen.frames[2])
        self.assertIn('[1/2] Evidence', screen.frames[3])
        self.assertIn('◀ focus', screen.frames[4])

    def test_enter_opens_selected_citation_in_ide(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'].append(dict(doc['annotations'][0], label='Second citation'))
        class Screen:
            def __init__(self):
                self.frames, self.frame = [], []
                self.keys = [ord('c'), curses.KEY_DOWN, ord('\n'), ord('q')]
            def keypad(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0)
        screen = Screen()
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), \
                patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), \
                patch.object(curses, 'has_colors', return_value=False), \
                patch.object(integration, 'open_annotation_in_ide', return_value=(self.source, 2)) as opened:
            integration.view_terminal(doc, 0)
        opened.assert_called_once_with(doc, 1)
        self.assertIn('Enter: open selected evidence in IDE', screen.frames[1])
        self.assertIn('Opened source.txt:2 in IDE', screen.frames[3])

    def test_opening_citation_index_does_not_open_ide_until_selection(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        class Screen:
            def __init__(self):
                self.frames, self.frame = [], []
                # The immediate Enter simulates a buffered/spurious key event.
                self.keys = [ord('c'), ord('\n'), ord('q')]
            def keypad(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0)
        screen = Screen()
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), \
                patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), \
                patch.object(curses, 'has_colors', return_value=False), \
                patch.object(integration, 'open_annotation_in_ide') as opened:
            integration.view_terminal(doc, 0)
        opened.assert_not_called()
        self.assertIn('Select or click evidence before pressing Enter', screen.frames[2])

    def test_citation_index_footer_arrows_are_clickable(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'].append(dict(doc['annotations'][0], label='Second citation'))
        class Screen:
            def __init__(self):
                self.frames, self.frame = [], []
                self.keys = [ord('c'), curses.KEY_MOUSE, curses.KEY_MOUSE, ord('q')]
            def keypad(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0)
        screen = Screen()
        events = [(0, 88, 22, 0, curses.BUTTON1_CLICKED),
                  (0, 82, 22, 0, curses.BUTTON1_CLICKED)]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False), patch.object(curses, 'getmouse', side_effect=events):
            integration.view_terminal(doc, 0)
        self.assertIn('[2/2] Second citation', screen.frames[2])
        self.assertIn('[1/2] Evidence', screen.frames[3])

    def test_raw_kitty_arrow_sequences_navigate_citation_index(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'].append(dict(doc['annotations'][0], label='Second citation'))
        class Screen:
            def __init__(self):
                self.frames, self.frame = [], []
                down = [27] + [ord(char) for char in '[1;1B']
                up = [27] + [ord(char) for char in '[1;1A']
                self.keys = [ord('c')] + down + up + [ord('q')]
            def keypad(self, value): pass
            def nodelay(self, value): pass
            def timeout(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0) if self.keys else -1
        screen = Screen()
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        self.assertIn('[2/2] Second citation', screen.frames[2])
        self.assertIn('[1/2] Evidence', screen.frames[3])

    def test_tab_and_shift_tab_move_between_evidence(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'].append(dict(doc['annotations'][0], label='Second citation'))
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.side_effect = [9, curses.KEY_BTAB, ord('q')]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        headings = [call.args[2] for call in screen.addnstr.call_args_list if call.args[0] == 0]
        self.assertTrue(any('[2/2] Second citation' in heading for heading in headings))
        self.assertEqual(headings[-1].split('] ', 1)[-1], 'Evidence')

    def test_shift_arrows_move_farther(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'] = [dict(doc['annotations'][0], label=f'Citation {i}') for i in range(1, 11)]
        class Screen:
            def __init__(self): self.frames, self.frame = [], []
            def keypad(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0)
        screen = Screen()
        screen.keys = [ord('c'), curses.KEY_SF, curses.KEY_SR, ord('q')]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        self.assertIn('[6/10] Citation 6', screen.frames[2])
        self.assertIn('[1/10] Citation 1', screen.frames[3])

    def test_dashboard_mouse_selects_citation(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'].append(dict(doc['annotations'][0], label='Second citation'))
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.side_effect = [curses.KEY_MOUSE, ord('q')]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False), patch.object(curses, 'getmouse', return_value=(0, 82, 15, 0, curses.BUTTON1_CLICKED)):
            integration.view_terminal(doc, 0)
        self.assertTrue(any('[2/2] Second citation' in call.args[2] for call in screen.addnstr.call_args_list))

    def test_annotation_copy_button_uses_system_clipboard(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.side_effect = [curses.KEY_MOUSE, ord('q')]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False), patch.object(curses, 'getmouse', return_value=(0, 90, 13, 0, curses.BUTTON1_CLICKED)), patch.object(integration, 'copy_to_clipboard') as copied:
            integration.view_terminal(doc, 0)
        copied.assert_called_once()
        self.assertIn('original evidence', copied.call_args.args[0])
        rendered = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any('[ COPY ]' in text for text in rendered))
        self.assertTrue(any('[ COPIED ]' in text for text in rendered))

    def test_sgr_click_on_annotation_copy_button_uses_system_clipboard(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        # SGR coordinates are one-based. (91, 14) lands on the first card's
        # copy row and is converted by the reader to screen position (90, 13).
        sgr_click = '\x1b[<0;91;14M\x1b[<0;91;14m'
        screen.getch.side_effect = [ord(char) for char in sgr_click] + [ord('q')]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False), patch.object(integration, 'copy_to_clipboard') as copied:
            integration.view_terminal(doc, 0)
        copied.assert_called_once()
        self.assertIn('original evidence', copied.call_args.args[0])

    def test_sgr_mouse_copy_button_is_not_a_source_drag(self):
        import curses
        from unittest.mock import MagicMock
        doc, _ = integration.load_snapshot(self.url)
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.side_effect = list(map(ord, '\x1b[<0;91;14M\x1b[<0;91;14mq'))
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False), patch.object(integration, 'copy_to_clipboard') as copied:
            integration.view_terminal(doc, 0)
        copied.assert_called_once()
        self.assertIn('original evidence', copied.call_args.args[0])

    def test_paste_split_across_reads_does_not_execute_commands(self):
        import curses
        from unittest.mock import MagicMock
        doc, _ = integration.load_snapshot(self.url)
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        # A network packet boundary interrupts the paste. q and / are pasted
        # text, then the actual r command marks reviewed after paste ends.
        screen.getch.side_effect = (list(map(ord, '\x1b[200~x')) + [-1]
                                   + list(map(ord, 'q/\x1b[201~rq')))
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        self.assertTrue(any('Reviewed 1' in call.args[2] for call in screen.addnstr.call_args_list))
        screen.get_wch.assert_not_called()

    def test_annotation_card_wraps_the_complete_note(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['annotations'][0]['note'] = 'First complete sentence. Second complete sentence. FINAL_UNTRUNCATED_TEXT'
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.return_value = ord('q')
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        rendered = '\n'.join(call.args[2] for call in screen.addnstr.call_args_list)
        self.assertIn('FINAL_UNTRUNCATED_TEXT', rendered)
        self.assertNotIn('…', rendered)

    @unittest.skipUnless(os.name == 'posix', 'Requires a Unix pseudoterminal')
    def test_terminal_overlay_draws_and_closes(self):
        import fcntl
        import pty
        import select
        import struct
        import termios
        import time
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack('HHHH', 24, 100, 0, 0))
        env = dict(os.environ, TERM='xterm-256color')
        process = subprocess.Popen([sys.executable, str(SCRIPTS / 'herdr_integration.py'), 'show', self.url], stdin=slave, stdout=slave, stderr=slave, env=env)
        os.close(slave)
        try:
            output = b''
            deadline = time.monotonic() + 5
            while b'q/Esc close' not in output and time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]:
                    try:
                        output += os.read(master, 65536)
                    except OSError:
                        break
            self.assertIn(b'PAGEGUIDE', output)
            self.assertIn(b'original evidence', output)
            os.write(master, b'q')
            self.assertEqual(process.wait(timeout=5), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            os.close(master)


    def test_multifile_overlay_shows_headers_separators_and_per_file_numbers(self):
        import curses
        a = Path(self.temp.name) / 'a.py'
        a.write_text('import os\n\ndef run():\n    return 1\n', encoding='utf-8')
        b = Path(self.temp.name) / 'b.toml'
        b.write_text('[plugin]\nname = "pg"\n', encoding='utf-8')
        ann = Path(self.temp.name) / 'a.json'
        ann.write_text(json.dumps([dict(start_line=3, end_line=4, label='Run', note='Entry', quote='def run():')]), encoding='utf-8')
        doc = pg.combine_sources([(str(a), str(ann)), (str(b), None)])
        self.assertIn('line_map', doc)
        self.assertEqual([f['name'] for f in doc['files']], ['a.py', 'b.toml'])

        class Screen:
            def __init__(self): self.frame, self.frames, self.keys = [], [], [ord('g'), ord('G'), ord('q')]
            def keypad(self, value): pass
            def nodelay(self, value): pass
            def getmaxyx(self): return (26, 100)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr=0): self.frame.append(text[:width])
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0)
        screen = Screen()
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'mouseinterval'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        rendered = '\n'.join(screen.frame)
        self.assertIn('FILE SEPARATOR', rendered)
        self.assertIn('Stacked files', rendered)
        self.assertIn('g/G files', rendered)
        self.assertIn('ANNOTATIONS', rendered)
        self.assertTrue(any('a.py' in piece and '1/2' in piece and '4 lines' in piece for piece in screen.frame))
        self.assertTrue(any('b.toml' in piece and '2/2' in piece and '2 lines' in piece for piece in screen.frame))
        self.assertTrue(any(piece.startswith('╭') for piece in screen.frame))
        self.assertTrue(any(piece.startswith('╰') for piece in screen.frame))
        self.assertIn('File 2/2: b.toml', screen.frames[1])
        self.assertIn('File 1/2: a.py', screen.frames[2])


    def test_bottom_panel_only_shows_search_and_shortcuts_hint(self):
        import curses
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.return_value = ord('q')
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(self.doc, 0)
        rendered = [call.args[2] for call in screen.addnstr.call_args_list]
        self.assertTrue(any('Ctrl+L / Ctrl+/ to search' in text for text in rendered))
        self.assertTrue(any('?  shortcuts' in text for text in rendered))
        for hidden_group in ('Navigation:', 'Search:', 'Evidence:', 'Actions:'):
            self.assertFalse(any(hidden_group in text for text in rendered), hidden_group)
        self.assertTrue(any(text.startswith('╭') for text in rendered))
        self.assertTrue(any(text.startswith('╰') for text in rendered))
        screen.move.assert_any_call(22, 6)

    def test_search_slash_only_highlights_while_typing_and_click_focuses_it(self):
        import curses
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.side_effect = [curses.KEY_MOUSE, 31, ord('q')]
        screen.get_wch.side_effect = ['r', 'e', 'v', 'i', 'e', 'w', '/', 't', 'h', 'i', 's', '\n']
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False), patch.object(curses, 'getmouse', return_value=(0, 3, 22, 0, curses.BUTTON1_CLICKED)):
            integration.view_terminal(self.doc, 0)
        slash_calls = [call for call in screen.addnstr.call_args_list if call.args[2] == ' / ']
        self.assertGreaterEqual(len(slash_calls), 3)
        self.assertFalse(slash_calls[0].args[4] & curses.A_REVERSE)
        self.assertTrue(any(call.args[4] & curses.A_REVERSE for call in slash_calls[1:-1]))
        self.assertFalse(slash_calls[-1].args[4] & curses.A_REVERSE)
        self.assertTrue(any(call.args[2] == 'review/this' for call in screen.addnstr.call_args_list))

    def test_raw_kitty_ctrl_slash_variant_opens_search(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        class Screen:
            def __init__(self):
                self.frames, self.frame = [], []
                self.keys = [27] + [ord(char) for char in '[95;5:1u'] + [12, ord('q')]
                self.search_keys = iter(['e', 'v', 'i', 'd', 'e', 'n', 'c', 'e', '\n'])
            def keypad(self, value): pass
            def nodelay(self, value): pass
            def timeout(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr=0): self.frame.append(text[:width])
            def move(self, y, x): pass
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0) if self.keys else -1
            def get_wch(self): return next(self.search_keys)
        screen = Screen()
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), \
                patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), \
                patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        self.assertTrue(any('Match 1/' in frame for frame in screen.frames))

    def test_enter_moves_to_next_search_match_and_command_enter_moves_back(self):
        import curses
        doc, _ = integration.load_snapshot(self.url)
        doc['source'] = 'hit one\nother\nhit two\nhit three'
        doc['lines'] = doc['source'].splitlines()
        class Screen:
            def __init__(self):
                self.frames, self.frame = [], []
                self.keys = [12, 10, 777, 12, ord('q')]
                self.search_keys = iter(['h', 'i', 't', '\n'])
            def keypad(self, value): pass
            def nodelay(self, value): pass
            def timeout(self, value): pass
            def getmaxyx(self): return (24, 120)
            def erase(self): self.frame = []
            def addnstr(self, y, x, text, width, attr=0): self.frame.append(text[:width])
            def move(self, y, x): pass
            def refresh(self): self.frames.append('\n'.join(self.frame))
            def getch(self): return self.keys.pop(0)
            def get_wch(self): return next(self.search_keys)
        screen = Screen()
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'KEY_COMMAND_ENTER', 777, create=True), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(doc, 0)
        match_two = next(i for i, frame in enumerate(screen.frames) if 'Match 2/3' in frame)
        self.assertTrue(any('Match 1/3' in frame for frame in screen.frames[match_two + 1:]))

    def test_question_mark_opens_shortcuts_panel(self):
        import curses
        from unittest.mock import MagicMock
        screen = MagicMock()
        screen.getmaxyx.return_value = (24, 120)
        screen.getch.side_effect = [ord('?'), ord('x'), ord('q')]
        with patch.object(curses, 'wrapper', side_effect=lambda fn: fn(screen)), patch.object(curses, 'curs_set'), patch.object(curses, 'mousemask'), patch.object(curses, 'has_colors', return_value=False):
            integration.view_terminal(self.doc, 0)
        rendered = [call.args[2] for call in screen.addnstr.call_args_list]
        for heading in ('NAVIGATION', 'SEARCH', 'ACTIONS', 'OTHERS'):
            self.assertTrue(any(heading in text for text in rendered), heading)
        self.assertTrue(any('Show this help' in text for text in rendered))


if __name__ == '__main__':
    unittest.main()

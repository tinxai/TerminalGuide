"""pg clarify: the sentence-length check, flag validation and the citations it saves."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from io import StringIO
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import clarify
import pageguide

LONG = ' '.join(['word'] * 35) + '.'


class ClarifyTest(unittest.TestCase):
    def test_long_sentence_found_and_short_one_left(self):
        found = clarify.long_sentences(f'Short one. {LONG}')
        self.assertEqual([w for _, w in found], [35])

    def test_code_fences_and_limit(self):
        text = f'```\n{LONG}\n```\nOk.'
        self.assertEqual(clarify.long_sentences(text), [])
        self.assertEqual(len(clarify.long_sentences(LONG, limit=40)), 0)

    def test_bullets_are_separate_sentences(self):
        half = ' '.join(['word'] * 20)
        self.assertEqual(clarify.long_sentences(f'- {half}\n- {half}'), [])

    def test_agent_flag_becomes_annotation_with_lines(self):
        text = 'First line.\nIt is a horror movie soundtrack generator.'
        notes = clarify.build_annotations(text, [dict(quote='horror movie soundtrack generator',
                                                      type='stacked-nouns', plain='a scary-sounding output maker')])
        self.assertEqual((notes[0]['start_line'], notes[0]['label']), (2, 'Stacked nouns'))
        self.assertTrue(notes[0]['note'].startswith('Plainly:'))

    def test_own_long_sentence_flag_replaces_the_automatic_one(self):
        notes = clarify.build_annotations(LONG, [dict(quote=LONG, type='long-sentence', plain='Split it.')])
        self.assertEqual(len(notes), 1)
        self.assertIn('Split it.', notes[0]['note'])

    def test_bad_flags_are_refused(self):
        for flag in (dict(quote='nope', type='other', plain='x'),
                     dict(quote='a', type='weird', plain='x'),
                     dict(quote='a', type='other', plain=' ')):
            with self.assertRaises(ValueError):
                clarify.build_annotations('a b c', [flag])

    def test_command_saves_one_citation_per_spot(self):
        with tempfile.TemporaryDirectory() as folder:
            text = Path(folder, 'a.md')
            text.write_text(f'Just calendar it.\n{LONG}\n')
            flags = Path(folder, 'f.json')
            flags.write_text(json.dumps([dict(quote='calendar it', type='noun-as-verb', plain='add it to the calendar')]))
            seen = {}

            def fake_save(doc, **kw):
                seen['doc'] = doc
                return [dict(number=i, label=n['label'], start_line=n['start_line'], end_line=n['end_line'],
                             url=f'https://x/{i}') for i, n in enumerate(doc['annotations'], 1)]

            out = StringIO()
            with patch('herdr_integration.save_snapshot', fake_save), patch('sys.stdout', out):
                code = clarify.main([str(text), '--flags', str(flags)], pageguide.make_document)
        self.assertEqual(code, 0)
        self.assertEqual([n['label'] for n in seen['doc']['annotations']], ['Noun used as a verb', 'Long sentence'])
        self.assertIn('2 hard spots marked', out.getvalue())

    def test_nothing_to_flag_saves_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            text = Path(folder, 'a.md')
            text.write_text('All clear here.\n')
            out = StringIO()
            with patch('sys.stdout', out):
                self.assertEqual(clarify.main([str(text)], pageguide.make_document), 0)
        self.assertIn('Nothing to flag', out.getvalue())


if __name__ == '__main__':
    unittest.main()

"""Red outline on a copy of a deck, placed from the PDF export's word boxes."""
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import herdr_integration as integration
import pdf_evidence as evidence
import pptx_evidence

DECK = ROOT / 'examples/slides/pageguide-demo.pptx'
PDF = ROOT / 'examples/slides/pageguide-demo.pdf'


@unittest.skipUnless(importlib.util.find_spec('pymupdf') and importlib.util.find_spec('pptx'),
                     'PyMuPDF and python-pptx are not installed')
class PptxEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        env = patch.dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'))
        env.start()
        self.addCleanup(env.stop)

    def cite(self, **kwargs):
        result = evidence.cite_pdf(str(PDF), 2, 'CAPTURE', 'Save the quote.', self.root / 'capture',
                                   slides=True, dpi=72, **kwargs)
        return integration.load_snapshot(result['citations'][0]['url'], verify_crop=False)

    def test_marks_a_copy_and_leaves_the_deck_alone(self):
        before = DECK.read_bytes()
        doc, index = self.cite(pptx=DECK)
        out = pptx_evidence.mark_deck(doc, index, self.root / 'marked.pptx')
        self.assertEqual(out['slide'], 2)
        self.assertEqual(DECK.read_bytes(), before)
        from pptx import Presentation
        prs = Presentation(str(self.root / 'marked.pptx'))
        shapes = [s for s in prs.slides[1].shapes if s.name == 'PageGuide evidence 1']
        self.assertEqual(len(shapes), 1)
        box = shapes[0]
        self.assertGreater(box.width, 0)
        self.assertLessEqual(box.left + box.width, prs.slide_width)
        self.assertLessEqual(box.top + box.height, prs.slide_height)
        other = [s for i, sl in enumerate(prs.slides) if i != 1 for s in sl.shapes if s.name.startswith('PageGuide')]
        self.assertEqual(other, [])

    def test_refuses_without_a_deck_or_after_it_changed(self):
        doc, index = self.cite()
        with self.assertRaises(ValueError):
            pptx_evidence.mark_deck(doc, index, self.root / 'a.pptx')
        copy = self.root / 'deck.pptx'
        copy.write_bytes(DECK.read_bytes())
        doc, index = self.cite_copy(copy)
        copy.write_bytes(DECK.read_bytes() + b'x')
        with self.assertRaises(ValueError):
            pptx_evidence.mark_deck(doc, index, self.root / 'b.pptx')

    def cite_copy(self, deck):
        result = evidence.cite_pdf(str(PDF), 2, 'CAPTURE', 'Save the quote.', self.root / 'capture2',
                                   slides=True, dpi=72, pptx=deck)
        return integration.load_snapshot(result['citations'][0]['url'], verify_crop=False)

    def test_each_citation_gets_its_own_marked_copy(self):
        urls = []
        for number, (page, quote) in enumerate([(1, 'Explain it. Then show the evidence.'), (2, 'CAPTURE')]):
            result = evidence.cite_pdf(str(PDF), page, quote, 'Note.', self.root / f'c{number}',
                                       slides=True, dpi=72, pptx=DECK)
            urls.append(result['citations'][0]['url'])
        from pptx import Presentation
        opened = []
        with patch.object(sys, 'platform', 'darwin'), \
             patch.object(pptx_evidence, 'open_powerpoint', lambda path, slide: opened.append((path, slide))):
            for url in urls:
                doc, index = integration.load_snapshot(url, verify_crop=False)
                pptx_evidence.PowerPointBridge().open(doc, index)
        self.assertNotEqual(opened[0][0], opened[1][0])
        for (path, slide) in opened:
            prs = Presentation(path)
            names = [s.name for s in prs.slides[slide - 1].shapes]
            self.assertIn('PageGuide evidence 1', names)

    def test_pptx_needs_slides_mode(self):
        with self.assertRaises(ValueError):
            evidence.cite_pdf(str(PDF), 2, 'CAPTURE', 'x', self.root / 'c', slides=False, pptx=DECK)

    def test_click_opens_deck_only_when_powerpoint_is_chosen(self):
        doc, index = self.cite(pptx=DECK)
        url = integration.save_snapshot(doc)[0]['url']
        with patch.object(sys, 'platform', 'darwin'), \
             patch.dict(os.environ, {'PAGEGUIDE_OPEN_PDF_IN': 'powerpoint'}), \
             patch.object(pptx_evidence, 'open_powerpoint') as opened:
            self.assertTrue(integration.open_pdf_in_skim(url))
        self.assertEqual(opened.call_args[0][1], 2)
        with patch.object(sys, 'platform', 'darwin'), \
             patch.dict(os.environ, {'PAGEGUIDE_OPEN_PDF_IN': ''}):
            self.assertFalse(integration.open_pdf_in_skim(url))


if __name__ == '__main__':
    unittest.main()

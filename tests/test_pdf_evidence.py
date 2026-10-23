"""Real PDF text coordinates, highlights, repeated passages and saved pixels."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS=Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'
sys.path.insert(0,str(SCRIPTS))
import pdf_evidence as pdf
import herdr_integration as integration
from evidence_image import validate_screenshot
from png_viewport import PNGViewport


@unittest.skipUnless(importlib.util.find_spec('pymupdf'),'Optional PyMuPDF is not installed')
class PDFEvidenceTests(unittest.TestCase):
    def setUp(self):
        import pymupdf
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'))
        env.start();self.addCleanup(env.stop)
        self.source=self.root/'paper.pdf'
        with pymupdf.open() as doc:
            page=doc.new_page(width=480,height=340)
            page.insert_text((20,40),'Read the current screenshot and',fontsize=10)
            page.insert_text((20,54),'draw evidence shapes here.',fontsize=10)
            page.insert_text((260,40),'Unrelated material in column two.',fontsize=10)
            page.insert_text((20,130),'A shared phrase appears here.',fontsize=10)
            page.insert_text((20,170),'Another shared phrase appears here.',fontsize=10)
            page.insert_text((20,220),'This inter-',fontsize=10)
            page.insert_text((20,234),'active evidence is helpful.',fontsize=10)
            doc.save(self.source)
        self.digest=hashlib.sha256(self.source.read_bytes()).hexdigest()

    def cite(self,quote='current screenshot and draw evidence',output='run',**kwargs):
        return pdf.cite_pdf(str(self.source),1,quote,'Explain the selected passage.',self.root/output,
                            source_url='https://example.com/paper.pdf',dpi=72,**kwargs)

    def test_multiline_highlight_stays_in_the_correct_column_and_original_is_untouched(self):
        import pymupdf
        result=self.cite()
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),self.digest)
        self.assertEqual(len(result['rectangles']),2)
        self.assertTrue(all(rect[2]<240 for rect in result['rectangles']))
        with pymupdf.open(result['highlighted_pdf']) as doc:
            self.assertEqual(len(list(doc[0].annots())),1)
            self.assertIn('Unrelated material',doc[0].get_text())
        doc,_=integration.load_snapshot(result['citations'][0]['url'])
        self.assertNotEqual(doc['screenshot']['sha256'],doc['original_screenshot']['sha256'])
        self.assertEqual(doc['source_url'],'https://example.com/paper.pdf#page=1')
        self.assertEqual(doc['evidence_region']['source_variant'],'annotated')
        region=doc['evidence_region']
        self.assertEqual(validate_screenshot(doc['detail_screenshot']),
            PNGViewport(validate_screenshot(doc['screenshot'])).crop(*[region[k] for k in ('x','y','width','height')]))
        # Native yellow annotation really changes rendered pixels at the match,
        # rather than only adding descriptive metadata.
        original=pymupdf.Pixmap(str(self.root/'run/original.png'))
        highlighted=pymupdf.Pixmap(str(self.root/'run/highlighted.png'))
        rect=result['rectangles'][0]
        changes=[(original.pixel(x,y),highlighted.pixel(x,y))
                 for x in range(int(rect[0]),int(rect[2])) for y in range(int(rect[1]),int(rect[3]))]
        self.assertTrue(any(a!=b and b[0]>b[2] and b[1]>b[2] for a,b in changes))

    def test_annotated_crop_is_bound_to_annotated_pixels_and_rejects_other_variants(self):
        result=self.cite()
        url=result['citations'][0]['url']
        identifier,_=integration.parse_url(url)
        snapshot=integration.storage_dir()/(identifier+'.json')
        doc=json.loads(snapshot.read_text())
        doc['evidence_region']['source_variant']='original'
        snapshot.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError,'different source'):integration.load_snapshot(url)
        doc['evidence_region']['source_variant']='made-up'
        snapshot.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError,'variant'):integration.load_snapshot(url)

    def test_repeated_quote_requires_explicit_occurrence_and_selects_only_that_one(self):
        with self.assertRaisesRegex(ValueError,'occurs 2 times'):self.cite('shared phrase')
        self.assertFalse((self.root/'run').exists())
        result=self.cite('shared phrase',occurrence=2)
        self.assertEqual(result['match_count'],2)
        self.assertTrue(all(rect[1]>150 for rect in result['rectangles']))
        with self.assertRaisesRegex(ValueError,'occurrence'):self.cite('shared phrase',output='bad',occurrence=3)

    def test_no_match_invalid_page_and_unsafe_inputs_do_not_fabricate_evidence(self):
        for quote in ('not in this document','screensho','\x1b[31mcurrent screenshot'):
            with self.subTest(quote=quote),self.assertRaises(ValueError):self.cite(quote)
        for page in (0,2,True):
            with self.subTest(page=page),self.assertRaises(ValueError):
                pdf.cite_pdf(str(self.source),page,'shared phrase','A note',self.root/'bad')
        self.assertFalse((self.root/'run').exists())

    def test_hyphenated_line_keeps_separate_word_coordinates(self):
        result=self.cite('interactive evidence')
        self.assertEqual(len(result['rectangles']),2)
        self.assertTrue(all(rect[2]<240 for rect in result['rectangles']))
        doc,_=integration.load_snapshot(result['citations'][0]['url'])
        self.assertIn('interactive evidence',doc['annotations'][0]['quote'])

    def test_rotated_page_crop_and_highlight_use_the_same_coordinate_system(self):
        import pymupdf
        rotated=self.root/'rotated.pdf'
        with pymupdf.open(self.source) as doc:
            doc[0].set_rotation(90);doc.save(rotated)
        self.source=rotated
        result=self.cite()
        doc,_=integration.load_snapshot(result['citations'][0]['url'])
        self.assertEqual((doc['screenshot']['width'],doc['screenshot']['height']),(340,480))
        region=doc['evidence_region']
        self.assertGreater(region['height'],region['width'])

    def test_artifact_removal_keeps_citation_readable_and_output_is_never_overwritten(self):
        result=self.cite()
        with self.assertRaises(FileExistsError):self.cite()
        self.source.unlink();shutil.rmtree(self.root/'run')
        doc,_=integration.load_snapshot(result['citations'][0]['url'])
        self.assertEqual(doc['pdf_evidence']['sha256'],self.digest)
        self.assertIn('current screenshot',doc['source'])
        validate_screenshot(doc['original_screenshot'])

    def test_cli_and_source_hash(self):
        process=subprocess.run([sys.executable,str(SCRIPTS/'pageguide.py'),'pdf','cite',str(self.source),
            '--page','1','--quote','current screenshot','--note','The supporting phrase.',
            '-o',str(self.root/'cli'),'--json'],capture_output=True,text=True,timeout=30)
        self.assertEqual(process.returncode,0,process.stderr)
        result=json.loads(process.stdout)
        self.assertEqual(result['sha256'],self.digest)
        self.assertTrue(result['citations'][0]['url'].startswith('https://pageguide.invalid/'))

    def test_slide_cli_saves_full_page_highlights_and_an_optional_verified_crop(self):
        process=subprocess.run([sys.executable,str(SCRIPTS/'pageguide.py'),'pdf','cite',str(self.source),
            '--slides','--page','1','--quote','current screenshot','--note','Read this slide in context.',
            '--dpi','72','-o',str(self.root/'slide'),'--json'],capture_output=True,text=True,timeout=30)
        self.assertEqual(process.returncode,0,process.stderr)
        result=json.loads(process.stdout)
        doc,_=integration.load_snapshot(result['citations'][0]['url'])
        self.assertEqual(result['document_kind'],'slides')
        self.assertEqual(doc['pdf_evidence']['document_kind'],'slides')
        self.assertTrue(doc['title'].startswith('Slide 1:'))
        self.assertEqual((doc['screenshot']['width'],doc['screenshot']['height']),(480,340))
        self.assertNotEqual(doc['screenshot']['sha256'],doc['original_screenshot']['sha256'])
        self.assertLess(doc['detail_screenshot']['width'],doc['screenshot']['width'])
        self.assertIn('Unrelated material',doc['source'])
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),self.digest)


class PDFMatchingTests(unittest.TestCase):
    def test_ligature_normalization_keeps_original_rectangles(self):
        blocks=pdf.text_blocks([(0,0,20,10,'ﬁnd',0,0,0),(22,0,50,10,'evidence',0,0,1)])
        match=pdf.locate(blocks,'find evidence')
        self.assertEqual(match['words'][0][4],'ﬁnd')
        self.assertEqual(match['quote'],'find evidence')

    def test_separate_columns_do_not_form_an_invented_phrase(self):
        blocks=pdf.text_blocks([(0,0,20,10,'current',0,0,0),(100,0,150,10,'screenshot',1,0,0)])
        with self.assertRaises(ValueError):pdf.locate(blocks,'current screenshot')


if __name__=='__main__':unittest.main()

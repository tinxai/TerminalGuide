"""Read original PDF pages locally and keep citations anchored to their evidence."""
import copy
import hashlib
import importlib.util
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock,patch

SCRIPTS=Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'
sys.path.insert(0,str(SCRIPTS))
import herdr_integration as integration
import pdf_evidence as evidence
import pdf_reader as reader
import web_evidence as web
from evidence_image import validate_screenshot


@unittest.skipUnless(importlib.util.find_spec('pymupdf'),'Optional PyMuPDF is not installed')
class PDFReaderTests(unittest.TestCase):
    def setUp(self):
        import pymupdf
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'))
        env.start();self.addCleanup(env.stop)
        self.source=self.root/'document.pdf'
        with pymupdf.open() as pdf:
            for i in range(4):
                page=pdf.new_page(width=300,height=400)
                page.insert_text((20,40),f'Page {i+1} supports the explanation.')
                page.draw_rect((40,90+i*20,160,180+i*20),color=(.2,.5,.8),fill=(.8,.9,1))
            pdf.save(self.source)
        self.result=evidence.cite_pdf(str(self.source),2,'supports the explanation',
            'Explain the cited second page.',self.root/'evidence',dpi=72)
        self.doc,_=integration.load_snapshot(self.result['citations'][0]['url'])
        self.navigator=reader.PDFNavigator();self.addCleanup(self.navigator.close)

    def test_original_pdf_is_deduplicated_and_browsable_after_input_removal(self):
        digest=self.doc['pdf_evidence']['sha256']
        self.assertEqual(reader.store_pdf(self.source.read_bytes()),digest)
        self.assertEqual(len(list(reader.document_path(digest).parent.glob('*.pdf'))),1)
        self.source.unlink();shutil.rmtree(self.root/'evidence')
        state=web.WebState()
        self.assertFalse(web.initial_crop(self.doc))
        with patch.object(reader,'KittyImage'):
            self.navigator.action('}',self.doc,state)
        self.assertEqual(state.pdf_page,3)
        self.assertEqual(self.navigator.pdf[2].get_text().strip(),'Page 3 supports the explanation.')
        self.navigator.action('e',self.doc,state)
        self.assertEqual(reader.current_page(self.doc,state),2)

    def test_navigated_pages_reapply_cited_highlights_from_the_same_document(self):
        import pymupdf
        doc=copy.deepcopy(self.doc)
        third=evidence.cite_pdf(str(self.source),3,'supports the explanation',
            'Third page evidence.',self.root/'third',dpi=72,color='blue')
        third_doc,_=integration.load_snapshot(third['citations'][0]['url'])
        self.navigator.collection=MagicMock()
        self.navigator.collection.doc={'documents':[{'snapshot':doc},{'snapshot':third_doc}]}
        with patch.object(reader,'KittyImage',side_effect=lambda record:record):
            images=self.navigator.render(doc,3)
            raw=validate_screenshot(images['annotated'])
            original=validate_screenshot(images['original'])
            self.assertNotEqual(hashlib.sha256(raw).hexdigest(),hashlib.sha256(original).hexdigest())
            pix=pymupdf.Pixmap(raw)
            self.assertEqual((pix.width,pix.height),(300,400))
            # Avoid calling close on the plain record fixtures.
            self.navigator.cache.clear()
        self.assertEqual(self.source.read_bytes(),reader.load_pdf_bytes(doc['pdf_evidence']['sha256']))

    def test_missing_or_tampered_document_keeps_the_current_evidence_selected(self):
        path=reader.document_path(self.doc['pdf_evidence']['sha256'])
        data=path.read_bytes();path.write_bytes(data+b'tamper')
        state=web.WebState()
        with self.assertRaisesRegex(ValueError,'hash'):self.navigator.action('}',self.doc,state)
        self.assertEqual(state.pdf_page,0)
        path.unlink()
        with self.assertRaisesRegex(ValueError,'missing'):self.navigator.action('}',self.doc,state)
        self.assertEqual(state.pdf_page,0)
        # Saved citation pixels remain available without the browsing document.
        loaded,_=integration.load_snapshot(self.result['citations'][0]['url'])
        validate_screenshot(loaded['screenshot'])

    def test_render_cache_is_bounded_and_navigation_does_not_wrap(self):
        state=web.WebState()
        images=[]
        def image(_):
            result=MagicMock();images.append(result);return result
        with patch.object(reader,'KittyImage',side_effect=image):
            for page in [1,3,4]:self.navigator.render(self.doc,page)
            self.assertEqual(len(self.navigator.cache),2)
            for image in images[:2]:image.close.assert_called_once()
            state.pdf_page=4
            self.navigator.action('}',self.doc,state)
            self.assertEqual(state.pdf_page,4)
            self.assertIn('Last PDF page',state.status)
            state.pdf_page=1
            self.navigator.action('{',self.doc,state)
            self.assertEqual(state.pdf_page,1)
        self.navigator.close()
        for image in images:image.close.assert_called_once()

    def test_page_keys_and_cited_page_button_draw_document_pages_in_the_same_pane(self):
        import curses
        screen=MagicMock();screen.getmaxyx.return_value=(36,130)
        screen.getch.side_effect=[curses.KEY_NPAGE,ord('o'),ord('e'),ord('q')]
        state=web.WebState()
        full,crop=MagicMock(),MagicMock()
        with patch.object(reader,'KittyImage',side_effect=lambda _:MagicMock()),patch.object(curses,'curs_set'),patch.object(curses,'mousemask'):
            web.run_web(screen,self.doc,state,{'annotated':full,'crop':crop})
        self.assertEqual(state.pdf_page,0)
        self.assertEqual(full.draw.call_count,2)
        crop.draw.assert_not_called()
        drawn='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('PDF page 3/4',drawn)
        self.assertIn('cited page 2 (E)',drawn)
        self.assertIn('[Next page]',drawn)

    def test_invalid_reader_metadata_and_symbolic_links_are_rejected(self):
        bad=copy.deepcopy(self.doc);bad['pdf_evidence']['sha256']='../../outside'
        with self.assertRaises(ValueError):integration.validate_snapshot(bad,0)
        bad=copy.deepcopy(self.doc);bad['pdf_evidence']['page_count']=True
        with self.assertRaises(ValueError):integration.validate_snapshot(bad,0)
        path=reader.document_path(self.doc['pdf_evidence']['sha256'])
        path.unlink();path.symlink_to(self.source)
        with self.assertRaisesRegex(ValueError,'symbolic'):reader.load_pdf_bytes(self.doc['pdf_evidence']['sha256'])

    def test_collection_returns_to_each_items_document_reading_position(self):
        import curses
        from collection_model import build_collection
        from collection_evidence import CollectionSession
        import json
        other=copy.deepcopy(self.doc)
        other.pop('pdf_evidence')
        web_url=integration.save_snapshot(other,source_url='https://example.org/website')[0]['url']
        manifest=self.root/'collection.json'
        manifest.write_text(json.dumps(dict(version=1,title='PDF and website',items=[
            dict(id='pdf',citation=self.result['citations'][0]['url']),dict(id='web',citation=web_url)],
            answer=[dict(text='Read the PDF and compare the website.',evidence=['pdf','web'])])))
        links=integration.save_snapshot(build_collection(manifest))
        doc,_=integration.load_snapshot(links[0]['url'])
        session=CollectionSession(doc,0);self.addCleanup(session.close)
        screen=MagicMock();screen.getmaxyx.return_value=(36,150)
        screen.getch.side_effect=[ord('}'),ord('n'),ord('p'),ord('q')]
        with patch.object(reader,'KittyImage',side_effect=lambda _:MagicMock()),patch.object(web.evidence_image,'KittyImage',side_effect=lambda _:MagicMock()),patch.object(curses,'curs_set'),patch.object(curses,'mousemask'),patch.object(curses,'has_colors',return_value=False):
            web.run_web(screen,session.source,session.state,session.graphics(),collection=session)
        self.assertEqual(session.active,0)
        self.assertEqual(session.state.pdf_page,3)
        self.assertEqual(session.views[1].pdf_page,0)
        drawn='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('PDF page 3/4',drawn)
        self.assertIn('example.org',drawn)


if __name__=='__main__':unittest.main()

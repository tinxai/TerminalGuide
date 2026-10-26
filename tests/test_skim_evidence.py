"""Native full-document highlights, verified quotes and safe Skim invocation."""
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock,patch

SCRIPTS=Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'
sys.path.insert(0,str(SCRIPTS))
import herdr_integration as integration
import pdf_evidence as evidence
import skim_evidence as skim
import web_evidence as web
from collection_model import build_collection


@unittest.skipUnless(importlib.util.find_spec('pymupdf'),'Optional PyMuPDF is not installed')
class SkimEvidenceTests(unittest.TestCase):
    def setUp(self):
        import pymupdf
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'))
        env.start();self.addCleanup(env.stop)
        self.source=self.root/'paper.pdf'
        with pymupdf.open() as pdf:
            for i in range(3):
                page=pdf.new_page(width=360,height=480)
                page.insert_text((20,40),f'Page {i+1}: evidence supports the claim.',fontsize=12)
                page.insert_text((20,90),'Original text stays selectable.',fontsize=12)
            pdf.set_toc([[1,'Original chapter',1]])
            pdf[1].set_rotation(90)
            pdf.save(self.source)
        self.digest=hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.citations=[]
        for page,color in [(1,'yellow'),(2,'blue')]:
            result=evidence.cite_pdf(str(self.source),page,'evidence supports the claim.',
                f'Explain the evidence on page {page}.',self.root/f'capture-{page}',label=f'Evidence {page}',color=color,dpi=72)
            self.citations.append(result['citations'][0]['url'])
        plan=dict(version=1,title='Paper explanation',items=[
            dict(id='first',citation=self.citations[0]),dict(id='second',citation=self.citations[1])],
            answer=[dict(text='These pages support the explanation.',evidence=['first','second'])])
        manifest=self.root/'collection.json';manifest.write_text(json.dumps(plan))
        self.collection=integration.save_snapshot(build_collection(manifest))
        self.doc,self.index=integration.load_snapshot(self.collection[1]['url'])

    def test_export_preserves_full_text_pages_and_embeds_highlights_with_notes(self):
        import pymupdf
        result=skim.export_pdf(self.doc,self.index,self.root/'skim')
        self.assertEqual((result['page'],result['page_count']),(2,3))
        self.assertEqual(len(result['highlights']),2)
        with pymupdf.open(self.source) as original,pymupdf.open(result['pdf']) as marked:
            self.assertEqual(len(marked),3)
            for number in range(3):self.assertEqual(marked[number].get_text(),original[number].get_text())
            for number in [0,1]:
                page=marked[number]
                annotations=list(page.annots())
                self.assertEqual(len(annotations),1)
                self.assertEqual(annotations[0].type[1],'Highlight')
                self.assertIn(f'Explain the evidence on page {number+1}.',annotations[0].info['content'])
                self.assertEqual(annotations[0].info['title'],'PageGuide')
            self.assertEqual(marked[1].rotation,90)
            self.assertEqual(marked.get_toc()[0],[1,'Original chapter',1])
            self.assertIn([2,'[2] Evidence 2',2],marked.get_toc())
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),self.digest)
        self.assertTrue((self.root/'skim/open-in-skim.applescript').exists())
        self.assertEqual(json.loads((self.root/'skim/evidence.json').read_text())['page'],2)
        with self.assertRaises(FileExistsError):skim.export_pdf(self.doc,0,self.root/'skim')

    def test_export_rechecks_quotes_and_recomputes_coordinates(self):
        changed=copy.deepcopy(self.doc)
        changed['documents'][0]['snapshot']['pdf_evidence']['requested_quote']='Fabricated words'
        with self.assertRaisesRegex(ValueError,'Quote not found'):skim.export_pdf(changed,1,self.root/'bad')
        self.assertFalse((self.root/'bad').exists())
        changed=copy.deepcopy(self.doc)
        changed['documents'][0]['snapshot']['pdf_evidence']['rectangles']=[[0,0,360,480]]
        result=skim.export_pdf(changed,1,self.root/'recomputed')
        import pymupdf
        with pymupdf.open(result['pdf']) as pdf:
            page=pdf[0];mark=next(page.annots())
            self.assertLess(mark.rect.height,40)

    def test_cli_exports_without_launching_a_viewer(self):
        process=subprocess.run([sys.executable,str(SCRIPTS/'pageguide.py'),'pdf','skim',
            self.collection[1]['url'],'-o',str(self.root/'cli'),'--json'],
            capture_output=True,text=True,timeout=30)
        self.assertEqual(process.returncode,0,process.stderr)
        result=json.loads(process.stdout)
        self.assertEqual(result['page'],2)
        self.assertTrue(Path(result['pdf']).exists())

    def test_mac_launcher_passes_file_path_as_data_and_reports_errors(self):
        result=skim.export_pdf(self.doc,1,self.root/'path with $quotes')
        with patch.object(skim.sys,'platform','darwin'),patch.object(skim.shutil,'which',return_value='/usr/bin/osascript'),patch.object(skim.subprocess,'run',return_value=MagicMock(returncode=0)) as run:
            skim.open_skim(result['pdf'],2)
            self.assertEqual(run.call_args.args[0],['/usr/bin/osascript',str(skim.SCRIPT),result['pdf'],'2'])
            self.assertNotIn('shell',run.call_args.kwargs)
            run.return_value=MagicMock(returncode=1,stderr='Automation denied')
            with self.assertRaisesRegex(ValueError,'Automation'):skim.open_skim(result['pdf'],2)
            run.side_effect=subprocess.TimeoutExpired('osascript',30)
            with self.assertRaisesRegex(ValueError,'30 seconds'):skim.open_skim(result['pdf'],2)
        with patch.object(skim.sys,'platform','linux'):
            with self.assertRaisesRegex(ValueError,'macOS'):skim.open_skim(result['pdf'],2)

    def test_bridge_reuses_export_and_opens_each_selected_citation_page(self):
        bridge=skim.SkimBridge()
        with patch.object(skim.sys,'platform','darwin'),patch.object(skim,'open_skim') as opened:
            first=bridge.open(self.doc,0)
            second=bridge.open(self.doc,1)
        self.assertEqual(first['pdf'],second['pdf'])
        self.assertEqual(opened.call_args_list[0].args,(first['pdf'],1))
        self.assertEqual(opened.call_args_list[1].args,(first['pdf'],2))
        self.assertEqual(second['page'],2)

    def test_pane_skim_control_uses_the_whole_collection_and_selected_item(self):
        import curses
        from collection_evidence import CollectionSession
        screen=MagicMock();screen.getmaxyx.return_value=(40,160)
        screen.getch.side_effect=[ord('x'),ord('q')]
        session=CollectionSession(self.doc,1);self.addCleanup(session.close)
        with patch.object(web.sys,'platform','darwin'),patch.object(web.evidence_image,'KittyImage',side_effect=lambda _:MagicMock()),patch.object(curses,'curs_set'),patch.object(curses,'mousemask'),patch.object(curses,'has_colors',return_value=False),patch.object(skim.SkimBridge,'open') as opened:
            web.run_web(screen,session.source,session.state,session.graphics(),collection=session)
        opened.assert_called_once_with(self.doc,1)
        self.assertTrue(any('[X Skim]' in call.args[2] for call in screen.addnstr.call_args_list))


if __name__=='__main__':unittest.main()

"""One answer, several immutable captures, real navigation and integrity checks."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock,patch
import zlib

SCRIPTS=Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'
sys.path.insert(0,str(SCRIPTS))
import pageguide as pg
import herdr_integration as integration
import collection_model as model
import collection_evidence as ui
import web_evidence as web
from evidence_image import SIGNATURE,read_screenshot
from png_viewport import chunk,PNGViewport


def png(color):
    rows=b''.join(b'\0'+bytes((color[k]+x*2+y)%256 for x in range(10) for k in range(3)) for y in range(8))
    return (SIGNATURE+chunk(b'IHDR',struct.pack('!IIBBBBB',10,8,8,2,0,0,0))
            +chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b''))


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'))
        env.start();self.addCleanup(env.stop)
        pdf=self.capture('paper','The router chooses a handler.\nVisual evidence uses screenshots.\n',
            [(1,'Router'),(2,'Visual evidence')],(250,220,0),page=4)
        web=self.capture('website','Download the extension here.\n',[(1,'Installation link')],(0,140,240))
        self.original_urls=pdf+web
        self.plan=dict(version=1,title='How the system works',items=[
            dict(id='router',citation=pdf[0]),dict(id='website',citation=web[0]),dict(id='visual',citation=pdf[1])],
            answer=[dict(text='A router selects the appropriate handler.',evidence=['router']),
                    dict(text='Visual evidence can be checked alongside installation instructions.',evidence=['visual','website'])])
        self.manifest=self.root/'collection.json';self.write_plan()

    def capture(self,name,text,notes,color,page=None):
        source=self.root/(name+'.txt');source.write_text(text)
        image=self.root/(name+'.png');image.write_bytes(png(color))
        doc=pg.make_document(str(source))
        doc['annotations']=pg.validate_notes([dict(start_line=line,end_line=line,label=label,
            note='Explain '+label+'.',quote=doc['lines'][line-1]) for line,label in notes],doc['lines'])
        doc['screenshot']=read_screenshot(image)
        if page:
            doc['pdf_evidence']={'page':page}
            doc['original_screenshot']=read_screenshot(image)
            crop=self.root/'passage.png';crop.write_bytes(PNGViewport(image.read_bytes()).crop(1,1,5,4))
            doc['detail_screenshot']=read_screenshot(crop)
            doc['evidence_region']=dict(x=1,y=1,width=5,height=4,source_sha256=doc['screenshot']['sha256'])
        return [c['url'] for c in integration.save_snapshot(doc,source_url='https://example.org/'+name)]

    def write_plan(self):self.manifest.write_text(json.dumps(self.plan))

    def saved(self,index=0):
        urls=integration.save_snapshot(model.build_collection(self.manifest))
        doc,selected=integration.load_snapshot(urls[index]['url'])
        return doc,urls,selected

    def run_screen(self,keys,session=None,width=150,height=36):
        import curses
        if session is None:session=ui.CollectionSession(self.saved()[0],0)
        screen=MagicMock();screen.getmaxyx.return_value=(height,width);screen.getch.side_effect=keys
        with patch.object(curses,'curs_set'),patch.object(curses,'mousemask'),patch.object(curses,'has_colors',return_value=False),patch.object(web.evidence_image,'KittyImage',side_effect=lambda *args:MagicMock()):
            web.run_web(screen,session.source,session.state,session.graphics(),collection=session)
        return session,screen

    def test_one_snapshot_keeps_every_source_after_original_captures_are_deleted(self):
        doc,links,index=self.saved(2)
        self.assertEqual(doc['version'],4)
        self.assertEqual(len(doc['documents']),2)
        self.assertEqual(len({integration.parse_url(c['url'])[0] for c in links}),1)
        for url in self.original_urls:
            identifier,_=integration.parse_url(url)
            (integration.storage_dir()/(identifier+'.json')).unlink(missing_ok=True)
        for path in self.root.glob('*.txt'):path.unlink()
        for path in self.root.glob('*.png'):path.unlink()
        self.manifest.unlink()
        loaded,index=integration.load_snapshot(links[2]['url'])
        source,local=model.selected_document(loaded,index)
        self.assertEqual((index,local),(2,1))
        self.assertIn('Visual evidence uses screenshots.',source['source'])
        session=ui.CollectionSession(loaded,index);session.select(1)
        self.assertIn('Download the extension',session.source['source'])
        self.assertIn('A router selects',integration.plain_excerpt(loaded,index))
        self.assertIn('[3] Visual evidence',integration.plain_excerpt(loaded,index))

    def test_bad_claims_ids_citations_and_duplicate_sources_are_rejected(self):
        variants=[]
        value=copy.deepcopy(self.plan);value['answer'][0]['evidence']=['missing'];variants.append(value)
        value=copy.deepcopy(self.plan);value['answer'][0]['evidence']=[];variants.append(value)
        value=copy.deepcopy(self.plan);value['items'][1]['id']='router';variants.append(value)
        value=copy.deepcopy(self.plan);value['items'][1]['citation']=value['items'][0]['citation'];variants.append(value)
        value=copy.deepcopy(self.plan);value['items'][0]['citation']='https://example.org/live';variants.append(value)
        value=copy.deepcopy(self.plan);value['items'][0]['citation']=None;variants.append(value)
        value=copy.deepcopy(self.plan);value['items'][0]['label']='bad\x1b[31m';variants.append(value)
        for plan in variants:
            with self.subTest(plan=plan):
                self.manifest.write_text(json.dumps(plan))
                with self.assertRaises(ValueError):model.build_collection(self.manifest)

    def test_limits_missing_sources_and_nested_collections(self):
        with patch.object(model,'MAX_COLLECTION_BYTES',1),self.assertRaisesRegex(ValueError,'80 MiB'):
            model.build_collection(self.manifest)
        doc,links,index=self.saved()
        self.plan['items'][0]['citation']=links[0]['url'];self.write_plan()
        with self.assertRaisesRegex(ValueError,'nested'):model.build_collection(self.manifest)

    def test_selected_image_tampering_fails_before_display_and_other_images_validate_on_selection(self):
        doc,links,index=self.saved()
        identifier,_=integration.parse_url(links[0]['url'])
        path=integration.storage_dir()/(identifier+'.json')
        changed=json.loads(path.read_text())
        changed['documents'][1]['snapshot']['screenshot']['sha256']='0'*64
        path.write_text(json.dumps(changed))
        # The selected PDF can open without decoding unrelated website pixels.
        loaded,_=integration.load_snapshot(links[0]['url'])
        session=ui.CollectionSession(loaded,0)
        with self.assertRaisesRegex(ValueError,'hash'):session.select(1)
        self.assertEqual(session.active,0)
        with self.assertRaisesRegex(ValueError,'hash'):integration.load_snapshot(links[1]['url'])
        with self.assertRaisesRegex(ValueError,'hash'):integration.save_snapshot(loaded)

    def test_crop_and_source_hash_tampering_and_out_of_range_targets(self):
        doc,links,index=self.saved()
        identifier,_=integration.parse_url(links[0]['url'])
        path=integration.storage_dir()/(identifier+'.json')
        changed=json.loads(path.read_text());changed['documents'][0]['snapshot']['evidence_region']['x']=2
        path.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError,'pixels'):integration.load_snapshot(links[0]['url'])
        bad=copy.deepcopy(doc);bad['documents'][0]['snapshot']['source']='invented'
        with self.assertRaisesRegex(ValueError,'source text'):model.validate_collection(bad)
        bad=copy.deepcopy(doc);bad['items'][0]['annotation']=99
        with self.assertRaises(ValueError):model.validate_collection(bad)
        with self.assertRaises(ValueError):integration.load_snapshot(links[0]['url'].rsplit('/',1)[0]+'/4')

    def test_keyboard_switches_between_pdf_and_web_and_restores_view_state(self):
        session,screen=self.run_screen([ord('+'),ord('n'),ord('o'),ord('p'),ord('q')])
        self.assertEqual(session.active,0)
        self.assertGreater(session.state.zoom,1)
        self.assertTrue(session.state.crop)
        self.assertFalse(session.views[1].original)
        rendered='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('ANSWER EVIDENCE',rendered)
        self.assertIn('How the system works',rendered)
        self.assertIn('Sources:',rendered)
        self.assertIn('PDF page 4',rendered)
        self.assertIn('example.org',rendered)

    def test_slide_defaults_and_user_view_state_survive_mixed_source_navigation(self):
        slide=self.capture('slides','Capture the supporting evidence.\n',[(1,'Capture')],(30,170,100),page=2)
        identifier,_=integration.parse_url(slide[0])
        path=integration.storage_dir()/(identifier+'.json')
        snapshot=json.loads(path.read_text())
        snapshot['pdf_evidence'].update(document_kind='slides',page_count=4)
        path.write_text(json.dumps(snapshot))
        self.plan['items'].append(dict(id='slide',citation=slide[0]))
        self.plan['answer'].append(dict(text='Capture evidence before review.',evidence=['slide']))
        self.write_plan();doc,_,_=self.saved()
        session=ui.CollectionSession(doc,3)
        self.assertFalse(session.state.crop)
        self.assertTrue(session.views[0].crop)
        self.assertFalse(session.views[1].crop)
        self.assertEqual(session.location(3),'Slide 2')
        session,screen=self.run_screen([ord('c'),ord('+'),ord('n'),ord('p'),ord('q')],session)
        self.assertEqual(session.active,3)
        self.assertTrue(session.state.crop)
        self.assertGreater(session.state.zoom,1)
        rendered='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('Slide 2/4 | Full slide (highlighted)',rendered)
        self.assertIn('Slide 2/4 | Crop',rendered)

    def test_answer_source_numbers_tabs_and_evidence_list_are_clickable(self):
        session,screen=self.run_screen([ord('q')])
        hit=next(h for h in session.clicks if h['target']==1)
        self.assertTrue(session.click(hit['x'],hit['y']))
        self.assertEqual(session.active,1)
        rows,_=session.rows('answer',40)
        targets=[target for _,hits in rows for _,_,target in hits]
        self.assertEqual(targets,[0,2,1])
        # Every source number is individually selectable, including a claim
        # supported by two different source captures.
        for _,hits in rows:
            for x,width,target in hits:
                session.select(target)
                self.assertEqual(session.active,target)

    def test_notes_reuse_rounded_cards_and_global_citation_numbers(self):
        self.plan['items'][1]['label']='Install PageGuide';self.write_plan()
        session,screen=self.run_screen([ord('n'),ord('s'),ord('q')])
        rendered='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('②  INSTALL PAGEGUIDE',rendered)
        self.assertIn('[ COPY ]',rendered)
        with patch.object(integration,'copy_to_clipboard') as copied:
            session.copy()
        self.assertTrue(copied.call_args.args[0].startswith('[2] Install PageGuide'))
        self.assertIn('https://example.org/website',copied.call_args.args[0])

    def test_narrow_layout_keeps_image_and_reads_notes_and_all_sources(self):
        for width in (50,80,110,150):
            session,screen=self.run_screen([ord('l'),ord('s'),ord('v'),ord('q')],width=width,height=30)
            self.assertTrue(session.state.details)
            rendered='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
            self.assertIn('Explain Router.',rendered)
            boxes=web.workspace_layout(30,width,7,True,True,True)
            self.assertIsNotNone(boxes['image'])
            self.assertGreater(boxes['image'][2],0)

    def test_review_flags_and_lazy_image_cache_survive_navigation(self):
        session,_=self.run_screen([ord('r'),ord('n'),ord('f'),ord('p'),ord('q')])
        self.assertEqual(session.marks,['reviewed','flagged','unread'])
        self.assertLessEqual(len(session.cache),2)
        images=[image for group in session.cache.values() for image in group.values()]
        session.close()
        for image in images:image.close.assert_called_once()

    def test_more_than_two_sources_evict_old_graphics_without_losing_view_state(self):
        third=self.capture('third','Another supporting passage.\n',[(1,'Another source')],(120,40,180))
        self.plan['items'].append(dict(id='third',citation=third[0]))
        self.plan['answer'].append(dict(text='Another claim.',evidence=['third']));self.write_plan()
        doc,_,_=self.saved();session=ui.CollectionSession(doc,0)
        with patch.object(web.evidence_image,'KittyImage',side_effect=lambda *args:MagicMock()):
            first=session.graphics();session.state.zoom=2
            session.select(1);second=session.graphics()
            session.select(3);session.graphics()
            self.assertEqual(len(session.cache),2)
            for image in first.values():image.close.assert_called_once()
            session.select(0);session.graphics()
            self.assertEqual(session.state.zoom,2)
            self.assertEqual(len(session.cache),2)
            for image in second.values():image.close.assert_called_once()
        session.close()

    def test_opening_a_late_citation_scrolls_to_its_linked_claim(self):
        self.plan['answer']=[dict(text='Earlier claim with several explanatory words. '*4,evidence=['router']) for _ in range(12)]
        self.plan['answer'].append(dict(text='Selected final explanation.',evidence=['visual']))
        self.write_plan();doc,_,_=self.saved(2)
        session,screen=self.run_screen([ord('q')],ui.CollectionSession(doc,2),width=80,height=24)
        self.assertGreater(session.state.scroll,0)
        rendered='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('Selected final explanation.',rendered)

    def test_mouse_reference_selects_the_corresponding_source_in_the_same_viewer(self):
        import curses
        session,screen=self.run_screen([ord('q')])
        # Choose a generated reference in the answer panel, not its tab/list.
        hit=next(h for h in session.clicks if h['target']==1 and h['x']>100)
        with patch.object(curses,'getmouse',return_value=(0,hit['x'],hit['y'],0,curses.BUTTON1_CLICKED)):
            session,_=self.run_screen([curses.KEY_MOUSE,ord('q')],session)
        self.assertEqual(session.active,1)
        self.assertIn('Download the extension',session.source['source'])

    def test_cli_returns_collection_citations_and_plain_excerpt(self):
        result=subprocess.run([sys.executable,str(SCRIPTS/'pageguide.py'),'collection',str(self.manifest),'--json'],
            capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        links=json.loads(result.stdout)
        self.assertEqual(len(links),3)
        result=subprocess.run([sys.executable,str(SCRIPTS/'herdr_integration.py'),'show',links[1]['url'],'--plain'],
            capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('Download the extension here.',result.stdout)
        self.assertIn('A router selects',result.stdout)


if __name__=='__main__':unittest.main()

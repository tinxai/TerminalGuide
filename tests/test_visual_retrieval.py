"""Real HTTP retrieval, provenance and immutable pixel-region evidence."""
import base64
import copy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zlib

SCRIPTS=Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'
sys.path.insert(0,str(SCRIPTS))
import visual_retrieval as visual
import herdr_integration as integration
from evidence_image import SIGNATURE, read_screenshot, validate_screenshot
from png_viewport import chunk, PNGViewport


def pixels(width=10,height=8):
    rows=b''.join(b'\0'+bytes(v for x in range(width) for v in (x*20,y*25,50)) for y in range(height))
    return SIGNATURE+chunk(b'IHDR',struct.pack('!IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b'')


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.request=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        value={'results':[{'hits':[{'article_id':1,'tile_index':0,'chunk_index':0,'score':.8,
                                    'url':'https://example.com/source'}]}]}
        self.send_response(200);self.end_headers();self.wfile.write(json.dumps(value).encode())
    def do_GET(self):
        self.send_response(200);self.end_headers();self.wfile.write(pixels())
    def log_message(self,*args):pass


class VisualRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.endpoint=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'))
        env.start();self.addCleanup(env.stop)
        self.image=self.root/'source.png';self.image.write_bytes(pixels())
    def imported(self,output='run'):
        return visual.collect('Find the colored region',[dict(path='source.png',title='Local fixture')],
                              self.root/output,'image-search-provided-order',root=self.root)

    def test_cli_search_fetches_real_tiles_and_records_provenance(self):
        result=subprocess.run([sys.executable,str(SCRIPTS/'pageguide.py'),'visual','search','Find a colored region',
                               '--endpoint',self.endpoint,'--top-k','1','-o',str(self.root/'api')],
                              capture_output=True,text=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stderr)
        value=json.loads(result.stdout);record=value['results'][0]
        self.assertEqual(self.server.request['queries'],[{'text':'Find a colored region'}])
        self.assertFalse(self.server.request['include_images'])
        self.assertEqual(record['source_url'],'https://example.com/source')
        self.assertEqual(record['score'],.8)
        self.assertEqual((self.root/'api/001.png').read_bytes(),pixels())
        doc,_=integration.load_snapshot(record['evidence']['citations'][0]['url'])
        self.assertFalse(doc['visual_retrieval']['reviewed'])
        self.assertIn('not yet visually reviewed',doc['source'])
        self.assertIn('not confidence',doc['source'])

    def test_import_preserves_order_without_claiming_pixelrag_ranking(self):
        value=self.imported()
        self.assertEqual(value['backend'],'image-search-provided-order')
        self.assertIsNone(value['results'][0]['score'])
        self.assertEqual(value['results'][0]['rank'],1)
        self.assertFalse(value['errors'])
        with self.assertRaises(FileExistsError):self.imported()

    def test_cited_region_and_original_survive_artifact_removal(self):
        value=self.imported()
        observed=visual.cite(value['manifest'],1,'The fixture region has a color gradient.\nThis is an agent observation.',box=[2,1,4,3])
        url=observed['citations'][0]['url']
        shutil.rmtree(self.root/'run')
        doc,_=integration.load_snapshot(url)
        self.assertEqual(validate_screenshot(doc['screenshot']),pixels())
        self.assertEqual(validate_screenshot(doc['detail_screenshot']),PNGViewport(pixels()).crop(2,1,4,3))
        self.assertTrue(doc['visual_retrieval']['reviewed'])
        self.assertIn('agent-authored',doc['source'])
        self.assertEqual(doc['evidence_region']['width'],4)
        self.assertEqual(doc['annotations'][0]['end_line'],len(doc['lines']))

    def test_changed_candidate_and_escaping_paths_are_rejected(self):
        value=self.imported();manifest=Path(value['manifest'])
        image=self.root/'run/001.png';image.write_bytes(pixels(9,8))
        with self.assertRaisesRegex(ValueError,'changed'):visual.cite(manifest,1,'An observation')
        altered=json.loads(manifest.read_text());altered['results'][0]['image']='../source.png'
        manifest.write_text(json.dumps(altered))
        with self.assertRaisesRegex(ValueError,'path'):visual.cite(manifest,1,'An observation')

    def test_invalid_regions_do_not_create_evidence(self):
        value=self.imported()
        for box in ([-1,0,2,2],[0,0,0,2],[9,0,2,2],[0,0,2,9],[True,0,2,2]):
            with self.subTest(box=box),self.assertRaises(ValueError):
                visual.cite(value['manifest'],1,'A region',box=box)
        with self.assertRaises(ValueError):visual.cite(value['manifest'],2,'A region')

    def test_tampered_crop_pixels_are_rejected_even_with_valid_crop_hash(self):
        value=self.imported();observed=visual.cite(value['manifest'],1,'A region',box=[2,1,4,3])
        url=observed['citations'][0]['url'];identifier,_=integration.parse_url(url)
        snapshot=integration.storage_dir()/(identifier+'.json')
        doc=json.loads(snapshot.read_text())
        other=self.root/'other.png';other.write_bytes(PNGViewport(pixels()).crop(0,0,4,3))
        doc['detail_screenshot']=read_screenshot(other);snapshot.write_text(json.dumps(doc))
        with self.assertRaisesRegex(ValueError,'pixels'):integration.load_snapshot(url)

    def test_link_preflight_defers_crop_decoding_but_opening_still_checks_pixels(self):
        import evidence_image
        value=self.imported();observed=visual.cite(value['manifest'],1,'A region',box=[2,1,4,3])
        url=observed['citations'][0]['url']
        with patch.object(evidence_image,'validate_detail_region',wraps=evidence_image.validate_detail_region) as validate:
            integration.load_snapshot(url,verify_crop=False)
            validate.assert_not_called()
            integration.load_snapshot(url)
            self.assertEqual(validate.call_count,1)
        identifier,_=integration.parse_url(url)
        snapshot=integration.storage_dir()/(identifier+'.json')
        doc=json.loads(snapshot.read_text());doc['evidence_region']['source_sha256']='0'*64
        snapshot.write_text(json.dumps(doc))
        integration.load_snapshot(url,verify_crop=False)
        with self.assertRaisesRegex(ValueError,'source image'):integration.load_snapshot(url)

    def test_bad_images_and_partial_failures_are_explicit(self):
        bad=self.root/'bad.png';bad.write_text('<html>not an image</html>')
        with patch.object(visual,'canonical_png',side_effect=ValueError('Invalid image')):
            result=visual.collect('Find evidence',[dict(path='bad.png')],self.root/'bad','image-search-provided-order',root=self.root)
        self.assertEqual(result['status'],'failed')
        self.assertFalse(result['results']);self.assertIn('Invalid image',result['errors'][0]['error'])
        result=visual.collect('Find evidence',[dict(path='missing.png'),dict(path='source.png')],self.root/'partial','image-search-provided-order',root=self.root)
        self.assertEqual(result['status'],'partial')
        self.assertEqual(result['results'][0]['rank'],2)

    def test_untrusted_tile_identifiers_urls_and_scores_are_rejected(self):
        hit=dict(article_id=1,tile_index=0,chunk_index=0,score=.8,url='https://example.com')
        for key,value in [('article_id','../secret'),('tile_index',True),('score',float('inf')),('url','file:///etc/passwd')]:
            bad=dict(hit);bad[key]=value
            response=json.dumps({'results':[{'hits':[bad]}]}).encode()
            with self.subTest(key=key),patch.object(visual,'fetch',return_value=response),self.assertRaises(ValueError):
                visual.pixelrag_candidates('question',self.endpoint,1)
        with self.assertRaises(ValueError):visual.source_url('Local_document')
        self.assertEqual(visual.source_url('Golden_Gate_Bridge',True),'https://en.wikipedia.org/wiki/Golden_Gate_Bridge')
        for url in ('file:///etc/passwd','https://user:password@example.com','javascript:alert(1)'):
            with self.subTest(url=url),self.assertRaises(ValueError):visual.http_url(url)

    def test_crop_requires_matching_source_hash_and_complete_metadata(self):
        source=self.root/'source.png'
        for fields in ({'evidence_region':{}},{'detail_screenshot':read_screenshot(source)}):
            report=self.root/'report.txt';report.write_text('Local report\n')
            doc=visual.pg.make_document(str(report));doc['annotations']=visual.pg.validate_notes([
                dict(start_line=1,label='Fixture',note='Fixture',quote='Local report')],doc['lines'])
            doc.update(fields)
            with self.assertRaises(ValueError):integration.save_snapshot(doc,screenshot=source)

    def test_optional_jpeg_decoder(self):
        try:
            import PIL
            from PIL import Image
            if int(PIL.__version__.split('.')[0])<10:self.skipTest('Needs optional Pillow>=10')
        except ImportError:self.skipTest('Needs optional Pillow>=10')
        import io
        buffer=io.BytesIO();Image.new('RGB',(10,8),(255,0,0)).save(buffer,format='JPEG')
        self.assertEqual(visual.png_size(visual.canonical_png(buffer.getvalue())),(10,8))

"""Real Chromium checks for website evidence and automation; no public network."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'skills/pageguide/scripts/pageguide.py'
HTML = b'''<html><title>Demo shop</title><body><h1>Shipping help</h1><p>Delivery takes two days.</p><label>Search<input id="search"></label><button onclick="document.querySelector('#result').textContent='Result: '+document.querySelector('#search').value">Search</button><p id="result"></p><a href="/next">Next</a><a href="/next">Duplicate</a><a href="/next">Duplicate</a></body></html>'''

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(404 if self.path == '/missing' else 200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.end_headers()
        self.wfile.write(HTML)
    def log_message(self, *args): pass

class WebChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join()
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = dict(os.environ, XDG_STATE_HOME=str(self.root / 'state'))
    def run_cli(self, args, input=None):
        return subprocess.run([sys.executable, str(CLI), 'web'] + args, input=input, text=True, capture_output=True, env=self.env, timeout=40)
    def test_find_quotes_and_no_match(self):
        for phrase, code in [('two days', 0), ('nonexistent', 1)]:
            result = self.run_cli(['find', self.url, phrase, '-o', str(self.root / phrase)])
            self.assertEqual(result.returncode, code, result.stderr + result.stdout)
            event = json.loads(result.stdout.splitlines()[-1])
            self.assertEqual(bool(event['citations']), code == 0)
            self.assertTrue(Path(event['screenshot']).is_file())
            if code == 0:
                snapshot = next((self.root / 'state/pageguide/evidence').glob('*.json'))
                docs = [json.loads(p.read_text()) for p in snapshot.parent.glob('*.json')]
                self.assertTrue(any(any(n.get('quote') == 'Delivery takes two days.' for n in d['annotations']) for d in docs))
                found = next(d for d in docs if any(n.get('quote') == 'Delivery takes two days.' for n in d['annotations']))
                self.assertEqual(found['version'], 2)
                self.assertEqual(found['screenshot']['mime'], 'image/png')
                self.assertEqual(found['source_url'], self.url + '/')
                self.assertIn('png_base64', found['screenshot'])
                self.assertIn('original_screenshot', found)
                self.assertNotEqual(found['original_screenshot']['sha256'], found['screenshot']['sha256'])
                self.assertEqual(event['visual_annotation']['label'], 'two days')
    def test_guide_fill_click_assert(self):
        steps = [dict(action='fill', target={'label':'Search'}, value='shipping'), dict(action='click', target={'role':'button','name':'Search'}), dict(action='assert_text', text='Result: shipping')]
        plan = self.root / 'steps.json'; plan.write_text(json.dumps(steps))
        result = self.run_cli(['guide', self.url, '--steps', str(plan), '-o', str(self.root / 'run')])
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        events = json.loads((self.root / 'run/trajectory.json').read_text())
        self.assertEqual(len(events), 6)
        self.assertTrue(events[-1]['assertion_passed'])
        self.assertIn('Before click', [e['label'] for e in events])

    def test_find_exposes_style_controls_in_captured_evidence(self):
        result=self.run_cli(['find',self.url,'two days','-o',str(self.root/'styled'),
                             '--color','red','--shape','zigzag','--style','ring',
                             '--size','S','--corners','sharp'])
        self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        event=json.loads(result.stdout.splitlines()[-1])
        self.assertIsNone(event['annotation_error'])
        appearance=event['visual_annotation']['appearance']
        self.assertEqual((appearance['color'],appearance['shape'],appearance['style']),
                         ('#ff3b30','zigzag','ring'))
        self.assertEqual((appearance['size'],appearance['corners']),('S','sharp'))
    def test_guide_stops_on_ambiguous_target(self):
        plan = self.root / 'steps.json'
        plan.write_text(json.dumps([dict(action='click', target={'role':'link','name':'Duplicate'}),dict(action='assert_text',text='Shipping help')]))
        result = self.run_cli(['guide',self.url,'--steps',str(plan),'-o',str(self.root/'run'),'--timeout','1000'])
        self.assertEqual(result.returncode, 2)
        events = json.loads((self.root/'run/trajectory.json').read_text())
        self.assertEqual(events[-1]['status'],'failed')
        self.assertFalse(any(e.get('assertion_passed') for e in events))
    def test_session_keeps_page_state(self):
        commands = [dict(action='open',url=self.url),dict(action='click',target={'role':'link','name':'Next'}),dict(action='assert_url',url=self.url+'/next'),dict(action='close')]
        result = self.run_cli(['session','-o',str(self.root/'run')], '\n'.join(json.dumps(c) for c in commands)+'\n')
        self.assertEqual(result.returncode,0,result.stderr)
        last=json.loads(result.stdout.splitlines()[-1])
        self.assertTrue(last['assertion_passed'])
        self.assertEqual(last['url'],self.url+'/next')
    def test_http_error_is_not_success(self):
        result=self.run_cli(['find',self.url+'/missing','help','-o',str(self.root/'run')])
        self.assertEqual(result.returncode,2)
        self.assertIn('HTTP 404',result.stdout)

    def test_callout_overlay_is_removed_and_original_retained(self):
        from playwright.sync_api import sync_playwright
        sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
        from web_browser import Browser
        with sync_playwright() as pw:
            engine=pw.chromium.launch()
            try:
                page=engine.new_page(viewport={'width':1000,'height':700})
                page.goto(self.url)
                before=page.locator('body').inner_text()
                browser=Browser(page,self.root/'capture')
                event=browser.capture('Evidence','two days',callout='Read this delivery time')
                self.assertIsNone(event['annotation_error'])
                self.assertEqual(event['visual_annotation']['label'],'Read this delivery time')
                self.assertTrue(Path(event['original_screenshot']).is_file())
                self.assertNotEqual(Path(event['screenshot']).read_bytes(),Path(event['original_screenshot']).read_bytes())
                self.assertEqual(page.locator('[data-pageguide-callout]').count(),0)
                self.assertEqual(page.locator('body').inner_text(),before)
                second=browser.capture('Another step','two days')
                self.assertNotEqual(event['visual_annotation']['appearance']['color'],
                                    second['visual_annotation']['appearance']['color'])
                with self.assertRaises(ValueError):
                    browser.execute(dict(action='click',target={'role':'button','name':'Search'},
                                         callout_style={'shape':'invalid'}))
                self.assertEqual(page.locator('#result').inner_text(),'')
                from web_callout import capture_callout
                from unittest.mock import patch
                original=page.screenshot
                calls=[]
                def broken(**kwargs):
                    calls.append(kwargs)
                    if len(calls)==2: raise RuntimeError('capture failed')
                    return original(**kwargs)
                with patch.object(page,'screenshot',side_effect=broken),self.assertRaisesRegex(RuntimeError,'capture failed'):
                    capture_callout(page,self.root/'broken.png',page.get_by_text('Delivery takes two days.',exact=True),'Evidence')
                self.assertEqual(page.locator('[data-pageguide-callout]').count(),0)
            finally:
                engine.close()

if __name__ == '__main__': unittest.main()

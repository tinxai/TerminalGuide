"""Optional native-WebMCP integration checks using local HTTPS route fixtures.

Run with the separate Playwright 1.60 environment described in examples/webmcp.
No requests reach Scratch: all URLs are served by Playwright route fixtures.
"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'examples/webmcp'))
import scratch_demo as demo
from herdr_integration import load_snapshot

HOME = '''<!doctype html><html><head><title>Local Scratch test fixture</title>
<style>body{min-height:900px;font:24px sans-serif;padding:80px}a{display:inline-block;padding:20px}</style>
</head><body><h1>Local route fixture</h1><a href="/projects/editor/?tutorial=getStarted">Create</a></body></html>'''
EDITOR = '''<!doctype html><html><head><title>Local editor fixture</title>
<style>body{min-height:900px;font:24px sans-serif;padding:80px}</style></head>
<body><h1>Editor fixture</h1><button role="tab">Code</button><p>Stage fixture</p></body></html>'''


class NativeWebMCPChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.env=patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'))
        self.env.start();self.addCleanup(self.env.stop)

    def route(self,page,home=HOME):
        def respond(route):
            html=EDITOR if '/projects/editor/' in route.request.url else home
            route.fulfill(status=200,content_type='text/html',body=html)
        page.route('**/*',respond)

    def test_probe_does_not_silently_add_or_execute_adapter(self):
        result=demo.run_demo(self.root/'probe',before_open=self.route)
        self.assertEqual(result['status'],'native_tools_unavailable')
        self.assertFalse(result['task_completed'])
        self.assertEqual(result['native_probe']['tools'],[])
        self.assertNotIn('adapter_tool',result)
        self.assertEqual(result['probe_evidence']['url'],demo.HOME)

    def test_native_tool_navigation_and_embedded_evidence_survive_browser_close(self):
        result=demo.run_demo(self.root/'adapter',demo_adapter=True,before_open=self.route)
        self.assertEqual(result['status'],'completed_with_local_demo_adapter',result)
        self.assertTrue(result['task_completed'])
        self.assertEqual(result['native_probe']['tools'],[])
        self.assertIn('executeTool',result['execution_api'])
        self.assertIn('local-pageguide-demo',result['tool_result'])
        persisted=json.loads((self.root/'adapter/result.json').read_text())
        self.assertTrue(persisted['task_completed'])
        for step in ('probe_evidence','final_evidence'):
            evidence=result[step]
            # Citation content must not depend on the browser or PNG artifacts.
            Path(evidence['screenshot']).unlink()
            Path(evidence['original_screenshot']).unlink()
            doc,_=load_snapshot(evidence['citations'][0]['url'])
            self.assertIn('screenshot',doc)
            self.assertIn('original_screenshot',doc)
            self.assertIn('appearance',doc['visual_annotation'])
            self.assertIn('Local PageGuide WebMCP test report',doc['source'])
        self.assertIn('temporary local PageGuide adapter',doc['source'])

    def test_adapter_rejects_unexpected_destination_without_navigating(self):
        bad_home=HOME.replace('/projects/editor/?tutorial=getStarted','https://example.net/unexpected')
        result=demo.run_demo(self.root/'bad',demo_adapter=True,
                             before_open=lambda page:self.route(page,bad_home))
        self.assertEqual(result['status'],'failed')
        self.assertFalse(result['task_completed'])
        # Chromium's testing API wraps callback exceptions in UnknownError;
        # verify the actual state instead of depending on its error wording.
        self.assertTrue(result['error'])
        trajectory=json.loads((self.root/'bad/trajectory.json').read_text())
        self.assertEqual(trajectory[-1]['url'],demo.HOME)
        self.assertNotIn('final_evidence',result)

    def test_browser_without_native_api_reports_unavailable(self):
        with patch.object(demo,'FLAGS',[]):
            result=demo.run_demo(self.root/'unsupported',demo_adapter=True,before_open=self.route)
        self.assertEqual(result['status'],'webmcp_unavailable')
        self.assertFalse(result['task_completed'])
        self.assertNotIn('adapter_tool',result)
        self.assertIn('probe_evidence',result)


if __name__=='__main__':
    unittest.main()

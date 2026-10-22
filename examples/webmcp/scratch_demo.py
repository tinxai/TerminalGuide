#!/usr/bin/env python3
"""Probe Scratch's native WebMCP tools, optionally run an explicitly local adapter."""
import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import pageguide as pg
from herdr_integration import save_snapshot
from web_browser import Browser

HOME = 'https://scratch.mit.edu/'
EDITOR_PATH = '/projects/editor/'
TOOL_NAME = 'pageguide_demo_open_scratch_editor'
FLAGS = ['--enable-experimental-web-platform-features', '--enable-features=WebMCP,WebMCPTesting']

# Read actual browser APIs; never install a WebMCP polyfill or fake tool registry.
PROBE = '''async () => {
    const api = document.modelContext || navigator.modelContext;
    const testing = navigator.modelContextTesting || document.modelContextTesting;
    const modern = !!api?.getTools && !!api?.executeTool;
    const legacy = !!testing?.listTools && !!testing?.executeTool;
    const tools = modern ? await api.getTools() : legacy ? await testing.listTools() : [];
    return {
      api: document.modelContext ? 'document.modelContext' : navigator.modelContext ? 'navigator.modelContext' : null,
      discovery: modern ? 'getTools' : legacy ? 'modelContextTesting.listTools' : null,
      execution: modern ? 'executeTool' : legacy ? 'modelContextTesting.executeTool' : null,
      register: typeof api?.registerTool === 'function',
      tools: tools.map(t => ({name:t.name, description:t.description, inputSchema:t.inputSchema}))
    };
}'''

ADAPTER = '''async name => {
    if (location.origin !== 'https://scratch.mit.edu' || location.pathname !== '/')
      throw new Error('Demo adapter only supports the Scratch homepage.');
    const api = document.modelContext || navigator.modelContext;
    await api.registerTool({
      name,
      description: 'LOCAL PAGEGUIDE TEST ADAPTER, not supplied by Scratch. Open the existing Create link.',
      inputSchema: {type:'object', properties:{}, additionalProperties:false},
      execute: async () => {
        const links = [...document.querySelectorAll('a')].filter(a =>
          a.innerText.trim() === 'Create' && a.getClientRects().length &&
          getComputedStyle(a).visibility !== 'hidden');
        if (links.length !== 1) throw new Error('Expected one visible Create link.');
        const target = new URL(links[0].href);
        if (target.origin !== 'https://scratch.mit.edu' || target.pathname !== '/projects/editor/')
          throw new Error('Create link does not point to the expected Scratch editor.');
        links[0].click();
        return JSON.stringify({adapter:'local-pageguide-demo', destination:target.href});
      }
    });
}'''

CALL = '''async name => {
    const api = document.modelContext || navigator.modelContext;
    if (api?.getTools && api?.executeTool) {
      const tools = await api.getTools();
      const matches = tools.filter(t => t.name === name);
      if (matches.length !== 1) throw new Error('Demo tool discovery is ambiguous.');
      return await api.executeTool(matches[0], {});
    }
    const testing = navigator.modelContextTesting || document.modelContextTesting;
    return await testing.executeTool(name, JSON.stringify({}));
}'''


def evidence(browser, label, report, target=None, callout=None, callout_style=None):
    """Embed both observed website pixels and an explicitly labelled local test report."""
    event = browser.capture(label, target=target, callout=callout,callout_style=callout_style)
    if event['screenshot_error']:
        raise RuntimeError('Screenshot capture failed: ' + event['screenshot_error'])
    if target is not None and event['annotation_error']:
        raise RuntimeError('Arrow capture failed: ' + event['annotation_error'])
    text = Path(event['text']).read_text()
    report_path = browser.output / ('report-' + str(event['step']) + '.txt')
    # Report metadata is labelled separately from the website's captured text.
    report_text = 'Local PageGuide WebMCP test report\n' + report + '\n\nCaptured website text:\n' + text
    report_path.write_text(report_text)
    doc = pg.make_document(str(report_path), title=label)
    doc['annotations'] = pg.validate_notes([
        dict(start_line=1, end_line=len(report.splitlines())+1, label=label,
             note='Local browser-test observations appear above the captured website text. The image shows the actual page at this step. A local adapter is not native Scratch support.',
             quote=report.splitlines()[0], kind='evidence')], doc['lines'])
    if event['visual_annotation']:
        doc['visual_annotation']=event['visual_annotation']
    links = save_snapshot(doc, screenshot=event['screenshot'], source_url=event['url'],
                          original_screenshot=event['original_screenshot'])
    return dict(url=event['url'], citations=links, screenshot=event['screenshot'],
                original_screenshot=event['original_screenshot'], report=str(report_path),
                visual_annotation=event['visual_annotation'])


def run_demo(output, demo_adapter=False, headed=False, before_open=None,code_demo=False):
    from playwright.sync_api import sync_playwright, expect
    if code_demo and not demo_adapter:
        raise ValueError('The coding demo requires explicit demo-adapter opt-in.')
    result = dict(task='Make the Scratch cat move 50 steps' if code_demo else 'Open Scratch Create editor', task_completed=False,
                  adapter_enabled=demo_adapter, artifacts=str(Path(output).resolve()))
    browser = None
    with sync_playwright() as pw:
        engine = pw.chromium.launch(headless=not headed, args=FLAGS)
        try:
            context = engine.new_context(viewport={'width':1280,'height':900}, locale='en-US')
            context.set_default_timeout(30000)
            page = context.new_page()
            if before_open:
                before_open(page)
            browser = Browser(page, output)
            result['browser_version'] = engine.version
            response = page.goto(HOME, wait_until='domcontentloaded', timeout=60000)
            if response and response.status >= 400:
                raise RuntimeError(f'Scratch returned HTTP {response.status}')
            create = page.get_by_role('link', name='Create', exact=True)
            expect(create).to_be_visible()
            probe = page.evaluate(PROBE)
            result['native_probe'] = probe
            report = (f'Browser: Chromium {engine.version}\n'
                      f'WebMCP API: {probe["api"] or "unavailable"}\n'
                      f'Site-provided tools before adapter: {len(probe["tools"])}\n'
                      f'Discovery API: {probe["discovery"] or "unavailable"}\n'
                      'No tools have been injected or called at this probe step.')
            result['probe_evidence'] = evidence(browser, 'Scratch native WebMCP probe', report,
                                                 target=create, callout='Create opens the editor')
            if not probe['register'] or not probe['discovery']:
                result['status'] = 'webmcp_unavailable'
                return result
            if not demo_adapter:
                result['status'] = 'native_probe_completed' if probe['tools'] else 'native_tools_unavailable'
                return result
            if any(t['name'] == TOOL_NAME for t in probe['tools']):
                raise RuntimeError('A site tool already uses the demo name; refusing to replace it.')
            page.evaluate(ADAPTER, TOOL_NAME)
            registered = page.evaluate(PROBE)
            if sum(t['name'] == TOOL_NAME for t in registered['tools']) != 1:
                raise RuntimeError('The browser did not register the local WebMCP tool.')
            result['adapter_tool'] = TOOL_NAME
            result['execution_api'] = registered['execution']
            # Calling WebMCP may destroy the JS context by navigating. A final
            # state assertion is required even if executeTool returns a value.
            try:
                result['tool_result'] = page.evaluate(CALL, TOOL_NAME)
            except Exception as exc:
                if 'Execution context was destroyed' not in str(exc):
                    raise
                result['tool_result'] = None
                result['navigation_context_destroyed'] = True
            page.wait_for_url('https://scratch.mit.edu/projects/editor/**', timeout=60000)
            code = page.get_by_role('tab', name='Code', exact=True)
            expect(code).to_be_visible(timeout=60000)
            if urlsplit(page.url).path != EDITOR_PATH:
                raise RuntimeError('Did not arrive at the Scratch editor.')
            result['status'] = 'completed_with_local_demo_adapter'
            result['final_evidence'] = evidence(browser, 'Scratch editor opened through WebMCP',
                f'Browser: Chromium {engine.version}\n'
                f'Tool executed through: {registered["execution"]}\n'
                f'Tool name: {TOOL_NAME}\n'
                'Tool origin: temporary local PageGuide adapter, not supplied by Scratch\n'
                f'Native tool count before adapter: {len(probe["tools"])}\n'
                f'Observed final URL: {page.url}\n'
                'Verified: Scratch editor URL and visible Code tab\n'
                'No login, publishing, or account changes were performed.',
                target=code, callout='Editor Code tab is visible')
            if code_demo:
                from scratch_code_adapter import run_code_demo
                result['opened_editor_evidence']=result.pop('final_evidence')
                result['coding']=run_code_demo(browser)
                result['final_evidence']=result['coding']['final_evidence']
            result['task_completed'] = True
            return result
        except Exception as exc:
            result['status'] = 'failed'
            result['error'] = pg.clean(str(exc))
            if browser is not None:
                browser.failure(exc)
                try:
                    browser.page.screenshot(path=str(browser.output/'failure.png'))
                    (browser.output/'failure-inputs.json').write_text(json.dumps(browser.page.locator('input').evaluate_all(
                        'els=>els.map(e=>({name:e.name,ariaLabel:e.getAttribute("aria-label"),value:e.value,visible:!!e.getClientRects().length}))'),indent=2))
                except Exception:
                    pass
            return result
        finally:
            # No browser/server stays running after either success or failure.
            engine.close()
            if browser is not None:
                (browser.output/'result.json').write_text(json.dumps(result,indent=2)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-o','--output',required=True, help='New artifact directory; never overwritten')
    parser.add_argument('--demo-adapter',action='store_true',help='Explicitly register a temporary local WebMCP Create tool; this is not native Scratch support')
    parser.add_argument('--headed',action='store_true')
    parser.add_argument('--code-demo',action='store_true',help='With --demo-adapter, build and run flag -> move 50 steps; save a local sb3 project')
    args = parser.parse_args()
    if args.code_demo and not args.demo_adapter:
        parser.error('--code-demo requires --demo-adapter')
    result = run_demo(args.output,args.demo_adapter,args.headed,code_demo=args.code_demo)
    print(json.dumps(result,indent=2))
    return 2 if result['status'] in ('failed','webmcp_unavailable') else 0


if __name__ == '__main__':
    sys.exit(main())

"""Playwright browsing with local page evidence. Optional dependency."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

import pageguide as pg
from herdr_integration import save_snapshot


def http_url(value):
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Use an http(s) URL without embedded credentials.')
    return value


def locator(page, target):
    if not isinstance(target, dict):
        raise ValueError('target must specify role/name, label, text, or css.')
    keys = [key for key in ('role', 'label', 'text', 'css') if key in target]
    if len(keys) != 1:
        raise ValueError('Use exactly one locator type.')
    key = keys[0]
    if key == 'role':
        return page.get_by_role(target[key], name=target.get('name'), exact=True)
    if key == 'label': return page.get_by_label(target[key], exact=True)
    if key == 'text': return page.get_by_text(target[key], exact=True)
    return page.locator(target[key])


class Browser:
    def __init__(self, page, output):
        self.page = page
        self.output = Path(output).resolve()
        self.output.mkdir(parents=True, exist_ok=False, mode=0o700)
        self.events = []

    def capture(self, label, query=None):
        page = self.page
        title, url = pg.clean(page.title()), pg.clean(page.url)
        source = pg.clean(page.locator('body').inner_text())
        if len(source.encode()) > pg.MAX_BYTES:
            raise ValueError('Page text exceeds 10 MiB; capture a smaller page.')
        stem = f'{len(self.events) + 1:03d}'
        path = self.output / (stem + '.txt')
        path.write_text(f'URL: {url}\nTitle: {title}\n\n' + source, encoding='utf-8')
        doc = pg.make_document(str(path), title=title)
        # Match only rendered page content, never generated URL/title metadata.
        hits = pg.find_matches(source, query, 1) if query else []
        notes = [dict(start_line=hit['line'] + 3, end_line=hit['line'] + 3,
                      label=f'Match: {query}', note=f'Literal page match at {url}. This captures text, not a semantic answer.',
                      quote=hit['text'], kind='evidence') for hit in hits[:50]]
        if not query:
            notes = [dict(start_line=1, end_line=min(12, len(doc['lines'])), label=label,
                          note=f'Page captured after this step. Source: {url}. Inspect the saved page before inferring task completion.',
                          quote=doc['lines'][0], kind='evidence')]
        doc['annotations'] = pg.validate_notes(notes, doc['lines'])
        screenshot = self.output / (stem + '.png')
        screenshot_error = None
        highlighted, original_style = None, None
        try:
            if query and hits:
                # Ground the viewport at a visible matching element. Text is
                # still saved in full; a single viewport cannot show all hits.
                for candidate in page.get_by_text(query, exact=False).all()[:100]:
                    if candidate.is_visible():
                        candidate.scroll_into_view_if_needed()
                        original_style = candidate.get_attribute('style')
                        candidate.evaluate("e => e.style.outline = '3px solid #ff9f1c'")
                        highlighted = candidate
                        break
            page.screenshot(path=str(screenshot), timeout=10000, animations="disabled")
            if page.url != url:
                raise ValueError('Page navigated during capture; inspect the destination again.')
        except Exception as exc:
            screenshot_error = pg.clean(str(exc))[:500]
        finally:
            if highlighted is not None:
                try:
                    highlighted.evaluate("(e, old) => old === null ? e.removeAttribute('style') : e.setAttribute('style', old)", original_style)
                except Exception:
                    pass  # Navigation may already have detached the old element.
        # Bundle the captured PNG with its text; citations never depend on an
        # artifact path surviving after the browser or output folder is removed.
        citations = save_snapshot(doc, screenshot=screenshot if screenshot_error is None else None,
                                  source_url=url) if notes else []
        elements_error = None
        try:
            elements = page.locator('a, button, input:not([type=password]), select, textarea').evaluate_all('''els => els.filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden').slice(0, 150).map(e => ({tag:e.tagName.toLowerCase(), text:(e.innerText || e.getAttribute('aria-label') || e.getAttribute('placeholder') || '').slice(0,200), href:e.tagName === 'A' ? e.href : undefined, type:e.getAttribute('type')}))''')
        except Exception as exc:
            elements = []
            elements_error = pg.clean(str(exc))[:500]
        event = dict(step=len(self.events) + 1, label=label, url=url, title=title,
                     captured_at=datetime.now(timezone.utc).isoformat(), text=str(path),
                     screenshot=str(screenshot) if screenshot_error is None else None,
                     screenshot_error=screenshot_error, matches=len(hits), citations=citations,
                     elements=elements, elements_error=elements_error, excerpt=source[:12000])
        self.events.append(event)
        self.save_manifest()
        return event

    def save_manifest(self):
        path = self.output / 'trajectory.json'
        temporary = self.output / '.trajectory.tmp'
        temporary.write_text(json.dumps(self.events, ensure_ascii=True, indent=2), encoding='utf-8')
        temporary.replace(path)

    def execute(self, step):
        from playwright.sync_api import expect
        if not isinstance(step, dict): raise ValueError('Each step must be an object.')
        action = step.get('action')
        if action not in ('open', 'inspect', 'find', 'click', 'fill', 'press', 'select', 'check', 'assert_text', 'assert_url'):
            raise ValueError('Unknown browser action: ' + str(action))
        page = self.page
        label = pg.clean(step.get('label') or action)
        if action == 'open':
            response = page.goto(http_url(step['url']), wait_until='domcontentloaded')
            if response and response.status >= 400:
                raise ValueError(f'HTTP {response.status}: {page.url}')
        elif action in ('click', 'fill', 'press', 'select', 'check'):
            target = locator(page, step.get('target'))
            expect(target).to_be_visible()
            target.scroll_into_view_if_needed()
            old_style = target.get_attribute('style')
            target.evaluate("e => e.style.outline = '3px solid #ff9f1c'")
            try:
                self.capture('Before ' + label)
            finally:
                # Do not leave evidence highlighting in the site's own styling.
                target.evaluate("(e, old) => old === null ? e.removeAttribute('style') : e.setAttribute('style', old)", old_style)
            if action == 'click':
                target.click()
                # Follow a newly opened tab when the click created one.
                page.wait_for_timeout(250)
                if page.context.pages[-1] != page:
                    self.page = page = page.context.pages[-1]
                page.wait_for_load_state('domcontentloaded')
            elif action == 'fill': target.fill(step['value'])
            elif action == 'press': target.press(step['key'])
            elif action == 'select': target.select_option(step['value'])
            else: target.set_checked(step.get('checked', True))
        elif action == 'assert_text':
            if not step.get('text'): raise ValueError('assert_text requires nonempty text.')
            expect(page.locator('body')).to_contain_text(step['text'])
        elif action == 'assert_url':
            expect(page).to_have_url(http_url(step['url']))
        elif action == 'find' and not step.get('query'):
            raise ValueError('find requires a nonempty query.')
        result = self.capture(label, step.get('query') if action == 'find' else step.get('text') if action == 'assert_text' else None)
        result['action'] = action
        result['assertion_passed'] = action in ('assert_text', 'assert_url')
        self.save_manifest()
        return result

    def failure(self, exc):
        error = dict(step=len(self.events) + 1, status='failed', error=pg.clean(str(exc)), url=self.page.url)
        self.events.append(error)
        self.save_manifest()
        return error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    for name in ('find', 'guide', 'session'):
        p = sub.add_parser(name)
        if name != 'session': p.add_argument('url')
        if name == 'find': p.add_argument('query')
        if name == 'guide': p.add_argument('--steps', required=True)
        p.add_argument('-o', '--output', required=True, help='New artifact directory; never overwrite an old run')
        p.add_argument('--headed', action='store_true')
        p.add_argument('--timeout', type=int, default=15000)
    args = parser.parse_args(argv)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('Web mode needs Playwright. Run: python3 -m pip install playwright==1.51.0; python3 -m playwright install chromium', file=sys.stderr)
        return 2
    browser = None
    try:
        if args.timeout <= 0: raise ValueError('timeout must be positive.')
        steps = None
        if args.mode == 'guide':
            steps = json.loads(Path(args.steps).read_text(encoding='utf-8'))
            if not isinstance(steps, list) or not steps or len(steps) > 100 or any(not isinstance(s, dict) for s in steps):
                raise ValueError('Guide needs an array of 1–100 step objects.')
            if steps[-1].get('action') not in ('assert_text', 'assert_url'):
                raise ValueError('End the guide with assert_text or assert_url to verify its outcome.')
        with sync_playwright() as pw:
            engine = pw.chromium.launch(headless=not args.headed)
            context = engine.new_context(viewport={'width': 1280, 'height': 900})
            context.set_default_timeout(args.timeout)
            browser = Browser(context.new_page(), args.output)
            def emit(value): print(json.dumps(value, ensure_ascii=True), flush=True)
            try:
                if args.mode == 'session':
                    emit({'status': 'ready', 'output': str(browser.output)})
                    for line in sys.stdin:
                        try:
                            step = json.loads(line)
                            if isinstance(step, dict) and step.get('action') == 'close': break
                            emit(browser.execute(step))
                        except Exception as exc:
                            emit(browser.failure(exc))
                else:
                    emit(browser.execute({'action': 'open', 'url': args.url}))
                    if args.mode == 'find':
                        result = browser.execute({'action': 'find', 'query': args.query})
                        emit(result)
                        return 0 if result['matches'] else 1
                    for step in steps: emit(browser.execute(step))
                    emit({'status': 'assertion_passed', 'note': 'The final assertion passed; judge whether it proves the requested task.', 'output': str(browser.output)})
            except Exception as exc:
                emit(browser.failure(exc))
                return 2
            finally:
                context.close()
                engine.close()
        return 0
    except Exception as exc:
        print('pageguide web: ' + pg.clean(str(exc)), file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())

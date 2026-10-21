"""Run explicitly after installing playwright and Chromium."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills/pageguide/scripts/pageguide.py"

with tempfile.TemporaryDirectory() as tmp:
    source, notes, report = [Path(tmp) / name for name in ("source.txt", "notes.json", "report.html")]
    source.write_text("API ready\nERROR: retry with backoff\nAPI succeeded\nliteral [x].*\n</script><script>window.pwned=true</script>\n", encoding="utf-8")
    notes.write_text(json.dumps([dict(start_line=2, label="Retry", note="Wait before trying again.",
                                    quote="retry with backoff", kind="jargon")]), encoding="utf-8")
    subprocess.run([sys.executable, str(CLI), "view", str(source), "--annotations", str(notes), "-o", str(report)], check=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto(report.as_uri())
        assert page.locator(".line").count() == 5
        assert page.evaluate("window.pwned === undefined")
        page.locator("#search").fill("API")
        assert page.locator("mark").count() == 2
        assert page.locator("#count").inner_text() == "1 / 2 matching lines"
        page.locator("#next").click()
        assert page.locator("#L3").get_attribute("class").endswith("search-active")
        page.locator("#search").fill("[x].*")
        assert page.locator("mark").count() == 1
        page.locator("#search").fill("missing")
        assert page.locator("#count").inner_text() == "No matches"
        page.locator("#search").press("Escape")
        page.locator("#notes .card").first.click()
        assert "selected" in page.locator("#L2").get_attribute("class")
        page.locator("#terms-tab").click()
        page.locator("#terms .card").filter(has_text="backoff").click()
        assert page.locator("#search").input_value() == "backoff"
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors, errors
        assert all(url.startswith("file:") for url in requests), requests
        browser.close()
print("Browser checks passed: search, navigation, glossary, mobile layout, injection, offline.")

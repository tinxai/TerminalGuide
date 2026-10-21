"""Exercise evidence previews with a real mouse, keyboard, and touch viewport."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills/pageguide/scripts/pageguide.py"

with tempfile.TemporaryDirectory() as tmp:
    source, notes, report = [Path(tmp) / n for n in ("source.txt", "notes.json", "report.html")]
    attack = '</script><img src=x onerror="window.pwned=true">'
    source.write_text("context before\nquoted first\nquoted second\ncontext after\n" + attack + "\n" + "\n".join(f"line {n}" for n in range(6, 141)), encoding="utf-8")
    notes.write_text(json.dumps([
        dict(start_line=2, end_line=3, label="Two-line evidence", note="A supported explanation.", quote="first\nquoted second"),
        dict(start_line=5, label="Untrusted text", note="Displayed literally.", quote=attack),
        dict(start_line=6, end_line=140, label="Long range", note="Preview is bounded."),
    ]), encoding="utf-8")
    subprocess.run([sys.executable, str(CLI), "view", str(source), "--annotations", str(notes), "-o", str(report)], check=True)
    # A preview must retain its saved evidence after the original file changes.
    source.write_text("changed after report generation", encoding="utf-8")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: requests.append(request.url))
        page.goto(report.as_uri())
        citation = page.locator(".citation").first
        preview = page.locator("#evidence-preview")
        scroll_before = page.locator("#source").evaluate("e => e.scrollTop")
        citation.hover()
        expect(preview).to_be_visible()
        expect(page.locator("#preview-meta")).to_contain_text("Lines 2–3")
        expect(page.locator("#preview-lines")).to_contain_text("context before")
        assert page.locator("#preview-lines mark").all_text_contents() == ["first", "quoted second"]
        assert page.locator("#preview-lines .cited").count() == 2
        assert page.locator("#source").evaluate("e => e.scrollTop") == scroll_before
        preview.hover()
        page.wait_for_timeout(300)
        expect(preview).to_be_visible()
        page.locator("h1").hover()
        expect(preview).to_be_hidden()

        citation.focus()
        expect(preview).to_be_visible()
        citation.press("ArrowDown")
        expect(page.locator("#preview-close")).to_be_focused()
        page.keyboard.press("Escape")
        expect(preview).to_be_hidden()
        expect(citation).to_be_focused()
        citation.press("Enter")
        expect(preview).to_be_visible()
        page.locator("h1").hover()
        page.wait_for_timeout(300)
        expect(preview).to_be_visible()  # click/Enter pins it
        page.locator("#preview-jump").click()
        expect(preview).to_be_hidden()
        expect(page.locator("#L2")).to_be_focused()
        assert "selected" in page.locator("#L2").get_attribute("class")

        page.locator(".citation").nth(1).hover()
        expect(preview).to_be_visible()
        expect(page.locator("#preview-lines")).to_contain_text(attack)
        assert page.locator("#preview-lines img").count() == 0
        assert page.evaluate("window.pwned === undefined")
        page.locator("h1").click()
        expect(preview).to_be_hidden()
        page.locator(".citation").nth(2).hover()
        expect(page.locator("#preview-hint")).to_contain_text("Preview shortened")
        assert page.locator(".preview-line").count() == 100

        mobile = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        touch = mobile.new_page()
        touch.goto(report.as_uri())
        touch.locator(".citation").first.tap()
        expect(touch.locator("#evidence-preview")).to_be_visible()
        box = touch.locator("#evidence-preview").bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390
        assert box["y"] >= 0 and box["y"] + box["height"] <= 844
        touch.locator("#preview-close").tap()
        expect(touch.locator("#evidence-preview")).to_be_hidden()
        assert not errors, errors
        assert all(url.startswith("file:") for url in requests), requests
        browser.close()
print("Evidence preview checks passed: hover, keyboard, touch, snapshots, quote highlighting, long ranges, and safe text rendering.")

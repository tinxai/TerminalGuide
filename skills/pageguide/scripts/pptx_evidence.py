"""Circle cited text on a copy of a PowerPoint deck and open it at that slide."""
import hashlib
from pathlib import Path
import subprocess
import sys
import time

from skim_evidence import selected_sources
from pdf_reader import load_pdf_bytes

SCRIPT = Path(__file__).with_name('powerpoint.applescript')
RED = 'E5252A'
PAD = 4  # PDF points of breathing room around the cited words
KEEP_DAYS = 7  # a marked copy older than this is removed even if its watcher died


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def deck_meta(source):
    meta = (source.get('pdf_evidence') or {}).get('pptx')
    if not isinstance(meta, dict) or not isinstance(meta.get('path'), str):
        raise ValueError('This citation has no PowerPoint deck. Cite the slide PDF with --pptx DECK.pptx.')
    return meta


def mark_deck(doc, index, output):
    """Write a copy of the deck with a red outline around each cited passage.

    The original deck is only read. Positions come from the PDF export's word
    boxes, scaled to the slide, so the circle does not depend on how the slide
    text happens to be split into shapes.
    """
    try:
        import pymupdf as fitz
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.enum.shapes import MSO_SHAPE
        from pptx.util import Pt
    except ImportError:
        raise ValueError('PowerPoint evidence needs python-pptx. Run: pg setup') from None
    selected, entries = selected_sources(doc, index)
    meta = deck_meta(selected)
    deck = Path(meta['path']).expanduser()
    if not deck.is_file():
        raise ValueError(f'The deck {deck} was not found.')
    if meta.get('sha256') and file_sha256(deck) != meta['sha256']:
        raise ValueError('The deck changed since it was cited; cite the slides again.')
    output = Path(output).expanduser().absolute()
    if output.exists():
        raise FileExistsError('Use a new output file; existing files are never overwritten.')
    pdf_bytes = load_pdf_bytes(selected['pdf_evidence']['sha256'])
    prs = Presentation(str(deck))
    slides = list(prs.slides)
    marked = []
    with fitz.open(stream=pdf_bytes, filetype='pdf') as pdf:
        if len(slides) != len(pdf):
            raise ValueError(f'The deck has {len(slides)} slides but the PDF has {len(pdf)} pages '
                             '(hidden slides are not exported); cite a PDF export of every slide.')
        for number, source, annotation_index in entries:
            if source['pdf_evidence'].get('pptx') != meta:
                continue
            ev = source['pdf_evidence']
            page = pdf[ev['page'] - 1]
            sx, sy = prs.slide_width / page.rect.width, prs.slide_height / page.rect.height
            rect = fitz.Rect(ev['rectangles'][0])
            for extra in ev['rectangles'][1:]:
                rect |= fitz.Rect(extra)
            rect = fitz.Rect(rect.x0 - PAD, rect.y0 - PAD, rect.x1 + PAD, rect.y1 + PAD) & page.rect
            shape = slides[ev['page'] - 1].shapes.add_shape(
                MSO_SHAPE.ROUNDED_RECTANGLE, int(rect.x0 * sx), int(rect.y0 * sy),
                int(rect.width * sx), int(rect.height * sy))
            shape.name = f'PageGuide evidence {number}'
            shape.fill.background()
            shape.line.color.rgb = RGBColor.from_string(RED)
            shape.line.width = Pt(3)
            shape.shadow.inherit = False
            marked.append(dict(number=number, slide=ev['page'], label=source['annotations'][annotation_index]['label']))
    if not marked:
        raise ValueError('No evidence to mark in this deck.')
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    prs.save(str(output))
    return dict(pptx=str(output), slide=selected['pdf_evidence']['page'], marked=marked)


def open_powerpoint(path, slide):
    if sys.platform != 'darwin':
        raise ValueError('Opening PowerPoint requires macOS. The marked deck can still be exported.')
    path = Path(path).expanduser().resolve()
    if not path.is_file() or type(slide) is not int or slide < 1:
        raise ValueError('Opening PowerPoint requires an existing deck and a positive slide number.')
    try:
        result = subprocess.run(['osascript', str(SCRIPT), str(path), str(slide)],
                                capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise ValueError('PowerPoint did not respond within 60 seconds. Check the macOS Automation prompt.') from None
    if result.returncode:
        raise ValueError('Could not open PowerPoint. ' + result.stderr.strip()[:1000])


def copies_dir():
    from herdr_integration import storage_dir
    return storage_dir() / 'pptx'


IS_OPEN_SCRIPT = ('on run argv\n'
              'tell application "System Events" to set isUp to (name of processes) contains "Microsoft PowerPoint"\n'
              'if not isUp then return "none"\n'
              'tell application "Microsoft PowerPoint" to set names to name of presentations\n'
              'if names contains (item 1 of argv) then return "open"\n'
              'return "closed"\nend run\n')


def is_open(name):
    """True or False for a deck by file name; None when PowerPoint is not running."""
    try:
        out = subprocess.run(['osascript', '-e', IS_OPEN_SCRIPT, name], capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired:
        return True  # unknown: keep the file
    if out.returncode:
        return True
    return {'open': True, 'closed': False}.get(out.stdout.strip())


def remove_copy(path):
    """Delete one marked copy; never anything outside the copies folder."""
    path = Path(path).absolute()
    if path.parent != copies_dir().absolute() or path.suffix != '.pptx' or path.name.startswith('~$'):
        raise ValueError('Not a PageGuide marked copy.')
    path.unlink(missing_ok=True)


def watch(path, interval=3, deadline=24 * 3600, check=None, sleep=time.sleep):
    """Delete the copy once PowerPoint no longer has it open (or has quit)."""
    check = check or is_open
    name, start = Path(path).name, time.time()
    end, opened = start + deadline, False
    while time.time() < end:
        state = check(name)
        if state:
            opened = True
        elif opened or state is None or time.time() - start > 120:  # never opened: give up
            sleep(2)  # re-check so a quick reopen of the same copy is not deleted under it
            if not check(name):
                remove_copy(path)
                return True
        sleep(interval)
    return False


def prune(keep_days=KEEP_DAYS, check=None):
    """Safety net for watchers that never ran: drop old copies PowerPoint does not hold."""
    check = check or is_open
    root = copies_dir()
    if not root.is_dir():
        return
    for item in root.glob('*.pptx'):
        if item.name.startswith('~$') or time.time() - item.stat().st_mtime < keep_days * 86400:
            continue
        if not check(item.name):
            item.unlink(missing_ok=True)


def start_watcher(path):
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), 'watch', str(path)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


class PowerPointBridge:
    """One marked copy per deck and citation set; changing citations only changes slide."""
    def __init__(self):
        self.copies = {}

    def open(self, doc, index):
        from herdr_integration import storage_dir
        if sys.platform != 'darwin':
            raise ValueError('Open in PowerPoint is available on macOS.')
        selected, entries = selected_sources(doc, index)
        meta = deck_meta(selected)
        # Citation numbers repeat across snapshots (each is number 1), so the
        # copy is keyed on what is marked: the deck, and each cited page and box.
        marks = tuple((src['pdf_evidence']['page'], str(src['pdf_evidence']['rectangles']))
                      for _, src, _ in entries if src['pdf_evidence'].get('pptx') == meta)
        key = (meta['path'], meta.get('sha256'), selected['pdf_evidence']['sha256'], marks)
        if key not in self.copies:
            root = storage_dir() / 'pptx'
            root.mkdir(parents=True, exist_ok=True, mode=0o700)
            name = hashlib.sha256(repr(key).encode()).hexdigest()[:12]
            target = root / f'{Path(meta["path"]).stem}-evidence-{name}.pptx'
            self.copies[key] = mark_deck(doc, index, target) if not target.exists() else dict(pptx=str(target))
        result = self.copies[key]
        if not Path(result['pptx']).exists():  # deleted after an earlier close
            del self.copies[key]
            return self.open(doc, index)
        open_powerpoint(result['pptx'], selected['pdf_evidence']['page'])
        prune()
        start_watcher(result['pptx'])
        return result


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'watch':
        watch(sys.argv[2])

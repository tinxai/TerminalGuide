"""Create the editable PageGuide slide demo; requires python-pptx."""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt


ROOT = Path(__file__).resolve().parent
NAVY = "152B38"
CREAM = "F5F2EA"
TEAL = "087F83"
ORANGE = "D95D39"
MUTED = "526672"
WHITE = "FFFFFF"
prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)


def box(slide, x, y, w, h, color, rounded=True):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
        Inches(x), Inches(y), Inches(w), Inches(h),
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor.from_string(color)
    shape.line.fill.background()
    if rounded:
        shape.adjustments[0] = 0.12
    return shape


def text(slide, x, y, w, h, value, size=22, color=NAVY, bold=False):
    frame = slide.shapes.add_textbox(
        Inches(x), Inches(y), Inches(w), Inches(h)
    ).text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = Inches(0.02)
    frame.margin_top = frame.margin_bottom = Inches(0.02)
    for i, line in enumerate(value.split("\n")):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.text = line
        paragraph.font.name = "DejaVu Sans"
        paragraph.font.size = Pt(size)
        paragraph.font.bold = bold
        paragraph.font.color.rgb = RGBColor.from_string(color)
        paragraph.space_after = Pt(12)


def slide(number, topic, title, subtitle):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = RGBColor.from_string(CREAM)
    box(s, 0, 0, 0.15, 7.5, TEAL, False)
    text(s, 0.6, 0.35, 12, 0.35, "PAGEGUIDE  /  " + topic.upper(), 12, TEAL, True)
    text(s, 0.6, 1.0, 12, 0.9, title, 36, NAVY, True)
    text(s, 0.6, 2.0, 12, 0.8, subtitle, 19, MUTED)
    text(s, 0.6, 7.02, 11, 0.25, "Editable slide demo  |  Local evidence, linked explanations", 10, MUTED)
    text(s, 12.1, 6.95, 0.65, 0.35, f"{number:02d}", 14, TEAL, True)
    return s


s = slide(1, "The idea", "Explain it. Then show the evidence.",
          "A small deck for testing slide explanations, text highlights and visual citations.")
for x, title, body, color in [
    (0.6, "FIND", "Locate the source\nbehind an answer.", TEAL),
    (4.75, "EXPLAIN", "Turn unfamiliar terms\ninto plain language.", NAVY),
    (8.9, "VERIFY", "Inspect the evidence\nwithout losing context.", ORANGE),
]:
    box(s, x, 3.25, 3.8, 2.65, color)
    text(s, x + 0.25, 3.55, 3.3, 0.5, title, 24, WHITE, True)
    text(s, x + 0.25, 4.35, 3.3, 1.2, body, 21, WHITE)

s = slide(2, "Execution flow", "From a question to a verifiable answer",
          "The agent explains the content; the evidence tools preserve the supporting source.")
for x, number, title, body in [
    (0.6, "01", "READ", "Inspect the relevant\nslides and figures."),
    (4.85, "02", "CAPTURE", "Save a quote, slide\nimage and annotation."),
    (9.1, "03", "REVIEW", "Open linked sources\nin one evidence pane."),
]:
    box(s, x, 3.1, 3.6, 2.7, WHITE)
    text(s, x + 0.2, 3.3, 0.8, 0.5, number, 19, TEAL, True)
    text(s, x + 0.2, 3.95, 3.2, 0.45, title, 23, NAVY, True)
    text(s, x + 0.2, 4.65, 3.2, 1.0, body, 19, MUTED)
for x in [4.27, 8.52]:
    box(s, x, 4.2, 0.5, 0.12, ORANGE, False)
    arrow = s.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x + 0.22), Inches(4.05), Inches(0.32), Inches(0.42))
    arrow.fill.solid()
    arrow.fill.fore_color.rgb = RGBColor.from_string(ORANGE)
    arrow.line.fill.background()
text(s, 0.7, 6.2, 12, 0.55, "One answer can link to evidence from several slides.", 22, TEAL, True)

s = slide(3, "Key terms", "Text and visual evidence, side by side",
          "Use text evidence for written claims and visual evidence for charts or diagrams.")
for x, title, body in [
    (0.6, "TEXT EVIDENCE", "An exact quote anchors the explanation\nto words on a specific slide.\n\nA highlight marks those words."),
    (6.85, "VISUAL EVIDENCE", "A saved slide image preserves layout,\nfigures, arrows and relationships.\n\nA crop focuses on the relevant region."),
]:
    box(s, x, 3.05, 5.85, 2.95, WHITE)
    text(s, x + 0.25, 3.3, 5.3, 0.5, title, 23, TEAL, True)
    text(s, x + 0.25, 4.05, 5.3, 1.9, body, 18, NAVY)
text(s, 0.7, 6.3, 12, 0.45, "A citation is a link to saved supporting evidence.", 22, ORANGE, True)

s = slide(4, "Current support", "Try slides through the PDF workflow",
          "This is a test deck. Direct PowerPoint import is not implemented in PageGuide yet.")
box(s, 0.6, 3.1, 7.5, 2.9, NAVY)
text(s, 0.9, 3.4, 6.9, 0.55, "PPTX  >  PDF  >  PAGEGUIDE", 26, WHITE, True)
text(s, 0.9, 4.25, 6.9, 1.45,
     "Export one PDF page per slide.\nHighlight selectable text; inspect visual regions.\nGroup relevant slides in one evidence collection.", 19, WHITE)
text(s, 8.65, 3.4, 3.95, 0.5, "WHAT TO CHECK", 21, TEAL, True)
text(s, 8.65, 4.15, 3.95, 1.8,
     "Scanned text needs OCR.\nAnimations are not preserved.\nA quote match verifies location,\nnot the explanation itself.", 18, NAVY)

target = ROOT / "pageguide-demo.pptx"
prs.save(target)
print(target)

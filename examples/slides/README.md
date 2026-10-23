# Slide evidence demo

`pageguide-demo.pptx` is an editable four-slide presentation about PageGuide.
`pageguide-demo.pdf` is its LibreOffice export, with one page per slide.
The deck uses editable text and shapes; it contains no macros or external assets.

Try the existing PDF evidence workflow:

```text
$pg explain examples/slides/pageguide-demo.pdf. Show the execution flow on slide 2, explain the terms on slide 3, and cite the current limitations on slide 4. Group highlighted evidence and slide images in one evidence pane.
```

Direct `.pptx` import is not implemented. The PDF copy lets you test slide evidence
now, without adding a new viewer or changing the skill invocation.
The skill uses `pdf cite --slides` for slide exports: the full slide opens with
its text highlights visible. **C** opens the optional passage crop; **V** returns
to the full slide. Citations from several slides can share one evidence pane.

To regenerate the deck, run `python generate_demo.py` with `python-pptx` installed.
Then export `pageguide-demo.pptx` to PDF using PowerPoint or LibreOffice.

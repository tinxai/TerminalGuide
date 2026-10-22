# Retrieval-first visual questions

Use this mode to answer questions about a photo, map, chart or other visual
content. Retrieve candidate images, inspect their pixels, and cite the image
that supports the answer. Do not start a scrolling/panning agent for this mode.
Website actions and live interactive maps remain separate tasks in web.md.

The helper is `SKILL_DIR/scripts/pageguide.py visual`. PNG retrieval/citation
uses Python 3.9+ with no extra dependencies or running browser. JPEG/WebP and
other still-image formats need optional Pillow>=10 in the invoking environment.
If available, use `~/.local/share/pageguide-visual-venv/bin/python` for those
imports; the main README documents creating that isolated environment.
The CLI retrieves and packages evidence; the coding agent supplies the visual
inspection and answer. A score alone does not prove relevance or an observation.

## Choose an image source

**PixelRAG index:** use `visual search` for queries that suit the index:

```sh
python3 SKILL_DIR/scripts/pageguide.py visual search \
  'Golden Gate Bridge photograph towers' --top-k 3 -o NEW_RUN --json
```

The default endpoint is https://api.pixelrag.ai, whose hosted corpus is Wikipedia
screenshot tiles, not arbitrary live web images. Use `--endpoint URL` for a
compatible PixelRAG index with other source material. Custom index hits must
provide original http(s) source-page URLs. No local embedding model or index
download is required to query the hosted API. The query is sent to that endpoint.

**Image/web search:** for recent events, particular photographs or missing index
coverage, use available image/web search tools to discover candidates. Preserve
both the source-page URL and actual image URL, then write an explicit manifest:

```json
{
  "query": "Photo question with enough event/date context",
  "candidates": [
    {"title": "A useful caption", "source_url": "https://example.org/story",
     "image_url": "https://example.org/photo.jpg"}
  ]
}
```

```sh
python3 SKILL_DIR/scripts/pageguide.py visual import CANDIDATES.json -o NEW_RUN --json
```

Import preserves the supplied order. It does **not** silently claim that PixelRAG
ranked unindexed web images. An explicit local `path` may replace `image_url`
for saved/uploaded images; paths are relative to the manifest or absolute.
No files beyond the listed candidates are collected. At most ten images are
accepted, with per-image byte/pixel limits. Animated content requires a chosen
still frame rather than silently selecting a frame.

## Inspect and cite

Search/import returns a `results.json` manifest, canonical PNG paths and
candidate citations. Inspect relevant images with the available image tool;
filenames are relative to the manifest directory. Candidates are explicitly
unreviewed until an observation is supplied. The saved images are retrieved
snapshots, not proof of the website's current state.

Check that the image matches the intended subject/event before answering. Resolve
ambiguous event/year context when it affects which image would answer the
question. If images disagree or remain unclear, report that instead of turning
a retrieval score into confidence.

After inspecting, save a concise observation, optionally selecting a region in
**the saved PNG's pixel coordinates**, independent of any DOM element:

```sh
python3 SKILL_DIR/scripts/pageguide.py visual cite NEW_RUN/results.json \
  --rank 1 --label 'Tower color' --note 'The towers in this photo appear orange-red.' \
  --box 551 97 290 182 --json
```

`--box` is x, y, width, height; omit it to cite the full image. Use coordinates
from the original saved PNG, accounting for any scaling in the image inspection
tool. Incorrect/out-of-bounds boxes fail. Image hashes prevent citing a changed
candidate; cropped pixels are checked against the declared source region.
Observation text is labelled agent-authored, separate from retrieved metadata.
No OCR or website quote is fabricated from the observation.

Return the new citation beside the answer and include the source-page link.
Tell the user to **Ctrl-click** the citation. A selected crop opens first;
**C** toggles crop/full, **V** restores the full image and **Q** closes.
Original and crop pixels are embedded in
one immutable snapshot; neither the browser nor the artifact directory needs
to remain available. Do not automatically open the evidence pane.

Network failures, missing images and unsupported formats are reported in the
manifest. Partial results retain their original ranks. Do not imply all requested
images were captured when errors are present. Re-running a retrieval needs a new
output directory; earlier evidence is never overwritten.

PixelRAG API reference: https://pixelrag.ai/docs

# Video evidence

Ask PageGuide a question about a video; it answers and cites **timestamps**.
Clicking a citation opens the video at that exact second — the embedded YouTube
player (or a local `<video>`) seeks there — and the supporting transcript line is
**highlighted**. A raw `https://youtube.com/watch?v=ID&t=SECs` deep link is also
printed so a click in the terminal opens real YouTube at that second.

This mirrors the existing `pdf cite` contract: the agent supplies a *checked
quote*, and the helper locates it deterministically and renders verifiable
evidence. Nothing here claims to understand the video pixels — the evidence is the
transcript cue at a timestamp, which a human can verify by watching.

## Surfaces

| Source | Evidence deep link | Viewer player | Seek mechanism |
|---|---|---|---|
| YouTube | `youtube.com/watch?v=<id>&t=<sec>s` | `youtube.com/embed/<id>?start=<sec>` iframe | reload iframe `src` with new `start` |
| Local file | viewer `#t=<sec>` (plus an `mpv`/`open` hint) | `<video>` | `video.currentTime = sec` |

## Pipeline — `pg video`

The deterministic helper does fetch + verify + render; the **agent** does the
reasoning. This is the same split as `pdf cite`.

1. `pg video transcript <spec>` → a timestamped transcript `[{start,end,text}]`.
   - `spec` is `yt:<id-or-url>` or `local:<path>`.
   - YouTube: `yt-dlp` auto-captions (VTT) → parsed. Fallbacks: stdlib `timedtext`
     fetch, then a bundled fixture `examples/video/<id>.transcript.json`.
   - Local: a sidecar `<stem>.transcript.json` / `.srt` / `.vtt` next to the file,
     else the `whisper` CLI, else a fixture.
2. The agent **reads** the transcript and chooses the answer and the evidence cues:
   each `{start,end,label,note,quote}`. `pg video candidates <spec>` is an optional
   retrieval aid — it ranks moments by on-field language (weighted lexicon, rolling
   duplicates collapsed) so the agent knows where to look, but it **names no answer**.
3. `pg video cite <manifest.json>` → **verifies** that every `quote` occurs in the
   transcript within its cued window, renders `assets/video_viewer.html`
   (player + transcript with the cue highlighted in a per-claim color), **and saves a
   standard PageGuide text snapshot** of the transcript so each cue is a normal
   `pageguide.invalid/evidence/<id>/<n>` citation. Output per evidence item:
   - `terminal:` — the PageGuide citation; Ctrl-click in Herdr or `pg open <url>`
     renders the cue highlighted in the terminal overlay, like every other citation.
     With `ffmpeg` (+ `yt-dlp` for YouTube) it embeds the **video frame** at the
     evidence timestamp so Herdr shows the moment beside the text (`--no-frame` skips).
   - `▶` headline — an OSC 8 hyperlink to the browser viewer at that second.
   - `youtube:` — the `watch?v=<id>&t=<sec>s` deep link.

## Why no auto-answer command

An earlier draft had `video ask` run a keyword goal detector end to end. On real
auto-captions it was wrong: the first line containing "goal" was a VAR *"goal
check"*, and the actual goal was called *"OH, BEAUTIFULLY IT'S FINISHED. FIRST TIME
HIT…"* — vocabulary a keyword list does not anticipate. Keyword matching can only
*narrow*, never *decide*; deciding is the agent's job. So the detector was retired
in favour of `candidates` (honest recall aid) + agent reasoning + verified `cite`.

## Manifest schema (`video cite`)

```json
{
  "video": { "kind": "youtube", "id": "ImduvQP0Fv8", "title": "..." },
  "question": "Who scores the first goal?",
  "answer": "The first goal is scored at 1:13 (see the cited commentary).",
  "transcript": [ { "start": 71.0, "end": 76.0, "text": "..." } ],
  "evidence": [
    { "start": 73.0, "end": 76.0, "label": "First goal",
      "note": "Commentary calls the opening goal here.",
      "quote": "and it's in the back of the net" }
  ]
}
```

`transcript` is optional — omit it and the helper fetches one from the `spec`.

## What is pluggable

- **Transcription.** Without `yt-dlp` / `whisper` / network, the fixtures drive a
  deterministic demo; the live fetchers are used automatically when the tooling
  exists. `brew install yt-dlp` enables real YouTube captions.
- **`candidates` ranking** is a weighted keyword lexicon — a recall aid, tunable in
  `video_evidence.py`, that narrows where to look. It never decides the answer.
- Auto-captions are often uppercase/unpunctuated and spell names phonetically (the
  real test video says "EZZA" for Eberechi Eze); the verifiable claim is always the
  cited cue, and the `cite` step rejects a quote it cannot find.

## Tests

`./test-video-feature.sh` runs offline and deterministically (inline transcripts;
no network):

- **A — YouTube** (`ImduvQP0Fv8`): `candidates` surfaces the goal cue near the top,
  a `cite` manifest with the correct quote produces the right `&t=` deep link and a
  viewer that embeds the seek, and a manifest with a quote absent from the transcript
  is **rejected** (the verification guardrail).
- **B — Local**: `ffmpeg` synthesizes a short clip with a sidecar transcript, and
  `cite` asserts the local `#t=` seek.

Fixture/inline transcripts are **synthetic** — the suite verifies the pipeline, not
a real match's events. The real-video behaviour is shown in the reference doc.

# Video evidence

Answer a question about a video with **timestamp** evidence: clicking a citation
seeks the player to that second and highlights the supporting transcript line.
Works for YouTube and local files. `spec` is `yt:<id-or-url>` or `local:<path>`.

The helper is deterministic: it fetches captions, **verifies** that each quote you
cite occurs inside its stated time window, and renders the viewer. **You** do the
reasoning — read the transcript, decide the answer, and pick the exact cue(s) that
prove it. Do not rely on keyword matching to pick the answer: commentary mentions
other goals, stats and VAR "goal checks", so the first line containing "goal" is
usually not the event asked about.

## Workflow

1. **Get the transcript.**
   ```sh
   pageguide.py video transcript yt:<id|url>        # or local:<path>
   ```
   YouTube uses `yt-dlp` auto-captions (install with `brew install yt-dlp` or
   `pipx install yt-dlp`); local files use a sidecar `<name>.transcript.json` /
   `.srt` / `.vtt`, else `whisper`. Without any of these it falls back to a bundled
   fixture and says so — never present fixture content as the real video.

2. **Narrow, then read.** Optionally shortlist moments:
   ```sh
   pageguide.py video candidates yt:<id|url> --top 12 [--keywords <name> ...]
   ```
   These are search hits ranked by on-field language, **not an answer**. Read the
   surrounding cues and confirm which one is the event asked about. Auto-captions are
   often uppercase/unpunctuated and spell names phonetically — note that when citing.

3. **Write a cite manifest** with the answer and the verbatim supporting cue(s):
   ```json
   {
     "video": { "kind": "youtube", "id": "<id>", "title": "..." },
     "question": "Who scores the first goal?",
     "answer": "<your answer, with the timecode>",
     "evidence": [
       { "start": 184.2, "end": 189.8, "label": "First goal",
         "note": "Why this cue proves it.",
         "quote": "A verbatim slice of the transcript at this time." }
     ]
   }
   ```
   `start` must fall inside a cue, and `quote` must appear in the transcript, or the
   next step fails. Omit `transcript` to let the helper refetch, or inline it to pin
   the exact captions you read.

4. **Cite and render.**
   ```sh
   pageguide.py video cite manifest.json -o evidence.html
   ```
   It prints the answer and, per evidence item, three ways to open the evidence:
   - **`terminal:`** — a `pageguide.invalid/evidence/<id>/<n>` citation. Ctrl-click it
     in Herdr (or run `pg open <url>`, add `--plain` for non-interactive) to read the
     evidence **in the terminal**: the transcript with the cited cue highlighted, the
     answer, the quote and the video link. This is the same overlay as every other
     PageGuide citation. When `ffmpeg` (and `yt-dlp` for YouTube) are available,
     `cite` also grabs the **video frame** at the evidence timestamp and embeds it, so
     Herdr shows the actual moment beside the text. Pass `--no-frame` to skip capture
     (and to stay offline for YouTube).
   - **`▶` headline** — an OSC 8 hyperlink (Herdr, iTerm2, WezTerm, kitty, GNOME
     Terminal). Ctrl/Cmd-click opens the browser viewer at that second: the embedded
     YouTube player seeks there (or the local `<video>` does) and the cue highlights.
   - **`youtube:`** — the plain `youtube.com/watch?v=<id>&t=<sec>s` deep link.

   macOS Terminal.app supports none of these clicks; use `open <viewer>` or
   `pg open <terminal-link>` there, or switch to a terminal with hyperlink support.

## Honesty

- Cite only what you have read in the transcript; the `cite` step rejects a quote it
  cannot find, which is the guardrail — don't work around it by loosening the quote.
- Say when the name comes from phonetic auto-captions, and when the transcript is a
  fixture rather than the real video.
- `candidates` is recall, not truth. A high score is a place to look, not an answer.

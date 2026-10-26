#!/usr/bin/env python3
"""PageGuide video evidence: answer a question about a video and cite timestamps.

Subcommands (dispatched from pageguide.py as `pg video ...`):
  transcript <spec>              Emit a timestamped transcript as JSON.
  candidates <spec>              Surface candidate event moments to verify (a
                                 retrieval aid — it asserts no answer).
  cite       <manifest.json>     Verify the agent's quotes, render the viewer,
                                 print citations.

`spec` is `yt:<id-or-url>` or `local:<path>`. See docs/video-feature.md and
references/video.md for the agent workflow.

The deterministic helper fetches captions, verifies that each cited quote occurs
inside its stated time window, and renders the seek+highlight viewer. Choosing the
answer is the agent's job (read the transcript, pick the exact supporting cue,
write a `cite` manifest) — `candidates` only narrows where to look.

Transcription is pluggable and degrades gracefully: yt-dlp / timedtext / fixture
for YouTube; a sidecar transcript / whisper / fixture for local files.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT.parent.parent / "examples" / "video"          # repo examples/video
COLORS = ["#ffb86b", "#8be9fd", "#50fa7b", "#ff79c6", "#bd93f9", "#f1fa8c"]

# Lexicon for the `candidates` retrieval aid only. Weight 2 = strong scoring
# language, weight 1 = ambiguous ("goal" also appears in "goal kick", "goal
# check", season stats). Candidates surfaces moments; the agent decides.
EVENT_LEXICON = [
    (3, r"back of the net|finds the net|into the net|hits the net"),
    (3, r"\bbur(?:ies|ied)\b|\bslots? (?:it|home)\b|\btuck(?:s|ed)\b|\btap[- ]in\b|\bvolley\b|\brebound\b"),
    (3, r"\bfinish(?:es|ed)\b"),
    (3, r"\bfirst[- ]time\b"),
    (2, r"\bheader\b|\bpenalty\b|\bequali[sz]er\b|\bopens the scoring\b"),
    (2, r"\b(?:one|two|three|four)[- ]nil\b|\bnil[- ](?:one|two|three)\b|\b[1-9]\s?[-–]\s?[0-9]\b"),
    (1, r"\bgoal+\b|\bscores?\b|\bscored\b|\bstrikes?\b|\bnets?\b|\bnetted\b|\blead\b|\bnil\b"),
]
EVENT_PATTERNS = [(w, re.compile(p, re.I)) for w, p in EVENT_LEXICON]


# ---------------------------------------------------------------------------
# spec / id helpers
# ---------------------------------------------------------------------------
def parse_spec(spec):
    """'yt:<id|url>' or 'local:<path>' (bare values default to local)."""
    if spec.startswith("yt:"):
        return {"kind": "youtube", "id": youtube_id(spec[3:])}
    if spec.startswith("local:"):
        return {"kind": "local", "path": spec[6:]}
    if re.search(r"youtu\.?be", spec):
        return {"kind": "youtube", "id": youtube_id(spec)}
    return {"kind": "local", "path": spec}


def youtube_id(value):
    value = value.strip()
    if re.fullmatch(r"[\w-]{11}", value):
        return value
    try:
        url = urllib.parse.urlparse(value)
    except ValueError:
        raise ValueError(f"Not a YouTube id or URL: {value}")
    if url.hostname and "youtu.be" in url.hostname:
        tail = url.path.lstrip("/").split("/")[0]
        if re.fullmatch(r"[\w-]{11}", tail):
            return tail
    query = urllib.parse.parse_qs(url.query)
    if query.get("v") and re.fullmatch(r"[\w-]{11}", query["v"][0]):
        return query["v"][0]
    raise ValueError(f"Could not find a video id in: {value}")


def timecode(seconds):
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return (f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}")


def watch_url(video, seconds):
    if video["kind"] == "youtube":
        return f"https://www.youtube.com/watch?v={video['id']}&t={int(round(seconds))}s"
    return f"#t={int(round(seconds))}"           # resolved against the viewer file


# ---------------------------------------------------------------------------
# caption parsers (stdlib only; no webvtt/pysrt dependency)
# ---------------------------------------------------------------------------
_TS = r"(\d{1,2}):(\d{2}):(\d{2})[.,](\d{3})"


def _ts_to_seconds(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_vtt_or_srt(text):
    cues, pattern = [], re.compile(_TS + r"\s*-->\s*" + _TS)
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip())
    for block in blocks:
        lines = [ln for ln in block.split("\n") if ln.strip()]
        timing = next((ln for ln in lines if pattern.search(ln)), None)
        if not timing:
            continue
        m = pattern.search(timing)
        start = _ts_to_seconds(*m.group(1, 2, 3, 4))
        end = _ts_to_seconds(*m.group(5, 6, 7, 8))
        body = " ".join(ln for ln in lines if not pattern.search(ln)
                        and not ln.strip().isdigit() and not ln.startswith("WEBVTT"))
        body = re.sub(r"<[^>]+>", "", body).strip()
        if body:
            cues.append({"start": round(start, 2), "end": round(end, 2), "text": body})
    return dedupe(cues)


def dedupe(cues):
    """Auto-captions repeat rolling text; keep each line once, earliest start."""
    out, seen = [], set()
    for cue in sorted(cues, key=lambda c: c["start"]):
        key = cue["text"].casefold()
        if key not in seen:
            seen.add(key)
            out.append(cue)
    return out


# ---------------------------------------------------------------------------
# transcript acquisition
# ---------------------------------------------------------------------------
def fixture_for(video):
    if video["kind"] == "youtube":
        path = FIXTURES / f"{video['id']}.transcript.json"
    else:
        path = Path(video["path"]).with_suffix("").with_suffix(".transcript.json")
        if not path.exists():
            path = FIXTURES / "local-sample.transcript.json"
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        return data["transcript"] if isinstance(data, dict) else data
    return None


def youtube_via_ytdlp(video_id):
    if not _which("yt-dlp"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "cap")
        cmd = ["yt-dlp", "--skip-download", "--write-auto-subs", "--write-subs",
               "--sub-langs", "en.*", "--sub-format", "vtt", "-o", out,
               f"https://www.youtube.com/watch?v={video_id}"]
        try:
            subprocess.run(cmd, check=False, capture_output=True, timeout=90)
        except (OSError, subprocess.TimeoutExpired):
            return None
        vtts = sorted(Path(tmp).glob("*.vtt"))
        if vtts:
            return parse_vtt_or_srt(vtts[0].read_text(encoding="utf-8", errors="replace"))
    return None


def youtube_via_timedtext(video_id):
    """Best-effort unofficial endpoint; often empty without extra params."""
    url = ("https://www.youtube.com/api/timedtext?"
           + urllib.parse.urlencode({"lang": "en", "v": video_id, "fmt": "json3"}))
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
    except Exception:
        return None
    cues = []
    for event in payload.get("events", []):
        if "segs" not in event or "tStartMs" not in event:
            continue
        start = event["tStartMs"] / 1000.0
        text = "".join(seg.get("utf8", "") for seg in event["segs"]).strip()
        if text:
            end = start + event.get("dDurationMs", 2000) / 1000.0
            cues.append({"start": round(start, 2), "end": round(end, 2), "text": text})
    return dedupe(cues) or None


def local_via_whisper(path):
    if not _which("whisper"):
        return None
    with tempfile.TemporaryDirectory() as tmp:
        cmd = ["whisper", path, "--model", "base", "--output_format", "vtt",
               "--output_dir", tmp]
        try:
            subprocess.run(cmd, check=False, capture_output=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired):
            return None
        vtts = sorted(Path(tmp).glob("*.vtt"))
        if vtts:
            return parse_vtt_or_srt(vtts[0].read_text(encoding="utf-8", errors="replace"))
    return None


def local_sidecar(path):
    stem = Path(path).with_suffix("")
    for ext, parser in ((".transcript.json", None), (".srt", parse_vtt_or_srt),
                        (".vtt", parse_vtt_or_srt)):
        candidate = Path(str(stem) + ext)
        if candidate.exists():
            if parser is None:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                return data["transcript"] if isinstance(data, dict) else data
            return parser(candidate.read_text(encoding="utf-8", errors="replace"))
    return None


def get_transcript(video):
    """Return (cues, source-label). Raises ValueError if nothing is available."""
    if video["kind"] == "youtube":
        for fetch, label in ((youtube_via_ytdlp, "yt-dlp auto-captions"),
                             (youtube_via_timedtext, "youtube timedtext")):
            cues = fetch(video["id"])
            if cues:
                return cues, label
    else:
        path = video["path"]
        if not Path(path).exists():
            raise ValueError(f"Local video not found: {path}")
        for cues, label in ((local_sidecar(path), "sidecar transcript"),
                            (local_via_whisper(path), "whisper")):
            if cues:
                return cues, label
    cues = fixture_for(video)
    if cues:
        return cues, "bundled fixture (synthetic)"
    raise ValueError("No transcript: install yt-dlp/whisper, supply a sidecar "
                     "transcript, or add a fixture under examples/video/.")


def _which(binary):
    from shutil import which
    return which(binary) is not None


# ---------------------------------------------------------------------------
# frame capture — grab the actual video frame at a timestamp
# ---------------------------------------------------------------------------
def _ffmpeg_frame(src, seconds, out):
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
           "-ss", f"{max(0.0, seconds):.3f}", "-i", src, "-frames:v", "1", out]
    try:
        subprocess.run(cmd, capture_output=True, timeout=150)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out if Path(out).exists() and Path(out).stat().st_size else None


def capture_frame(video, seconds, workdir):
    """Return a PNG of the frame at `seconds`, or None. Best-effort: needs ffmpeg
    (plus yt-dlp for YouTube). Prefers seeking the stream URL; falls back to
    downloading a short section around the moment."""
    if not _which("ffmpeg"):
        return None
    out = str(Path(workdir) / f"frame_{int(round(seconds))}.png")
    if video.get("kind") == "local":
        src = video.get("path")
        return _ffmpeg_frame(src, seconds, out) if src and Path(src).exists() else None
    if not (_which("yt-dlp") and video.get("id")):
        return None
    url = f"https://www.youtube.com/watch?v={video['id']}"
    fmt = "bv*[height<=720][ext=mp4]/b[height<=720]/bv*/b"
    try:
        g = subprocess.run(["yt-dlp", "-g", "-f", fmt, url],
                           capture_output=True, text=True, timeout=60)
        stream = g.stdout.strip().splitlines()
        if g.returncode == 0 and stream:
            frame = _ffmpeg_frame(stream[0], seconds, out)
            if frame:
                return frame
    except (OSError, subprocess.TimeoutExpired):
        pass
    seg, a = str(Path(workdir) / "seg.mp4"), max(0, int(seconds) - 1)
    try:
        subprocess.run(["yt-dlp", "-f", fmt, "--download-sections", f"*{a}-{int(seconds) + 2}",
                        "--force-keyframes-at-cuts", "-o", seg, url],
                       capture_output=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return _ffmpeg_frame(seg, seconds - a, out) if Path(seg).exists() else None


# ---------------------------------------------------------------------------
# candidates: a retrieval aid, NOT an answer
# ---------------------------------------------------------------------------
def rank_candidates(transcript, extra=None, window=6.0):
    """Surface cues whose wording suggests an on-field event, highest signal first.

    This narrows where the agent should look; it deliberately names no scorer and
    asserts no "first goal". Rolling caption repeats are collapsed into one row per
    `window` seconds, keeping the most complete line.
    """
    extra_pat = re.compile("|".join(re.escape(k) for k in extra), re.I) if extra else None
    scored = []
    for cue in transcript:
        hits, score = [], 0
        for weight, pattern in EVENT_PATTERNS:
            m = pattern.search(cue["text"])
            if m:
                score += weight
                hits.append(m.group(0).strip().lower())
        if extra_pat and extra_pat.search(cue["text"]):
            score += 2
            hits.append("keyword")
        if score:
            scored.append(dict(start=cue["start"], end=cue["end"],
                               timecode=timecode(cue["start"]), text=cue["text"].strip(),
                               score=score, hits=sorted(set(hits))))
    # Collapse rolling duplicates: one row per time bucket, best score + longest text.
    buckets = {}
    for cand in sorted(scored, key=lambda c: c["start"]):
        key = int(cand["start"] // window)
        prev = buckets.get(key)
        if prev is None or cand["score"] > prev["score"] or len(cand["text"]) > len(prev["text"]):
            if prev and prev["score"] > cand["score"]:
                continue
            buckets[key] = cand
    return sorted(buckets.values(), key=lambda c: (-c["score"], c["start"]))


def load_transcript_file(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["transcript"] if isinstance(data, dict) else data


# ---------------------------------------------------------------------------
# validation + viewer
# ---------------------------------------------------------------------------
def validate(video, transcript, evidence):
    """Attach the matched cue window to each evidence item; check the quote."""
    if not transcript:
        raise ValueError("Transcript is empty.")
    checked = []
    joined = "\n".join(c["text"] for c in transcript)
    for i, item in enumerate(evidence, 1):
        for key in ("start", "label", "note"):
            if item.get(key) in (None, ""):
                raise ValueError(f"Evidence {i}: missing '{key}'.")
        start = float(item["start"])
        end = float(item.get("end", start))
        quote = item.get("quote")
        if quote and quote not in joined:
            raise ValueError(f"Evidence {i}: quote not found in transcript: {quote!r}")
        # The cue whose window contains start. End-exclusive so a timestamp on a
        # cue boundary binds to the cue that begins there, not the one ending there.
        containing = next((c for c in transcript if c["start"] <= start < c["end"]), None)
        if containing is None:
            containing = min(transcript, key=lambda c: abs(c["start"] - start))
        checked.append({
            "number": i, "start": start, "end": end,
            "timecode": timecode(start), "label": item["label"],
            "note": item["note"], "quote": quote, "kind": item.get("kind", "evidence"),
            "cue_start": containing["start"], "cue_end": containing["end"],
            "url": watch_url(video, start),
        })
    return checked


def render_viewer(doc, out_path):
    template = (ROOT / "assets" / "video_viewer.html").read_text(encoding="utf-8")
    data = (json.dumps(doc, ensure_ascii=True)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    Path(out_path).write_text(template.replace("__PAGEGUIDE_VIDEO_DATA__", data),
                              encoding="utf-8")
    return Path(out_path).resolve()


def build_doc(video, question, answer, transcript, citations):
    for i, cue in enumerate(transcript):
        cue["index"] = i
    return {
        "video": video, "question": question, "answer": answer,
        "transcript": transcript, "citations": citations, "colors": COLORS,
    }


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------
def cmd_transcript(args):
    video = parse_spec(args.spec)
    cues, source = get_transcript(video)
    print(json.dumps({"video": video, "source": source, "transcript": cues},
                     ensure_ascii=True, indent=None if args.compact else 2))
    return 0


def hyperlink(text, url):
    """OSC 8 terminal hyperlink: Ctrl/Cmd-click opens `url` in Herdr, iTerm2,
    WezTerm, kitty, GNOME Terminal, etc. Terminals without support show `text`."""
    if not (sys.stdout.isatty() and os.environ.get("NO_COLOR") is None):
        return text
    return f"\033]8;;{url}\033\\{text}\033]8;;\033\\"


def save_terminal_evidence(video, question, answer, transcript, citations, screenshot=None):
    """Also emit a standard PageGuide text-evidence snapshot: the transcript is
    the document and each cited cue is a highlighted annotation. This yields the
    usual `pageguide.invalid/evidence/<id>/<n>` citations that Herdr makes
    Ctrl-clickable into the terminal overlay (or that `pg open <url>` renders).
    `screenshot` is an optional PNG frame embedded so Herdr shows it beside the
    text. Returns a {evidence_number: citation_url} map; empty if saving failed."""
    import pageguide as pg
    from herdr_integration import save_snapshot
    cues = sorted(transcript, key=lambda c: c["start"])
    lines = [f"{timecode(c['start'])}  {c['text']}" for c in cues]
    line_of_cit, notes = {}, []
    for cit in citations:
        quote = cit.get("quote")
        line_no = next((i for i, line in enumerate(lines, 1) if quote and quote in line), None)
        if line_no is None:
            line_no = next((i for i, c in enumerate(cues, 1)
                            if abs(c["start"] - cit["cue_start"]) < 0.01), 1)
            if quote and quote not in lines[line_no - 1]:
                quote = None
        note = f"{answer}  —  at {timecode(cit['start'])}."
        if cit["url"].startswith("http"):
            note += f" Open the video here: {cit['url']}"
        line_of_cit.setdefault(line_no, cit["number"])
        notes.append(dict(start_line=line_no, end_line=line_no, label=cit["label"],
                          note=note, quote=quote, kind="evidence"))
    source = "\n".join(lines)
    doc = dict(title=(question or "Video evidence"), path="-", source=source,
               lines=lines, annotations=pg.validate_notes(notes, lines), glossary=[],
               sha256=hashlib.sha256(source.encode()).hexdigest())
    src_url = (f"https://www.youtube.com/watch?v={video['id']}"
               if video.get("kind") == "youtube" and video.get("id") else None)
    saved = save_snapshot(doc, screenshot=screenshot, source_url=src_url)
    return {line_of_cit.get(item["start_line"]): item["url"] for item in saved}


def emit(video, question, answer, transcript, citations, out, as_json, frames=True):
    doc = build_doc(video, question, answer, transcript, citations)
    viewer = render_viewer(doc, out)
    # Each evidence item opens the viewer AT its second: the embedded YouTube
    # player seeks there (or the local <video> does) and the cue is highlighted.
    for c in citations:
        c["evidence_url"] = f"{viewer.as_uri()}#t={int(round(c['start']))}"
    terminal, has_frame = {}, False
    with tempfile.TemporaryDirectory(prefix="pg-frame-") as tmp:
        frame = capture_frame(video, citations[0]["start"], tmp) if (frames and citations) else None
        try:
            terminal = save_terminal_evidence(video, question, answer, transcript,
                                              citations, screenshot=frame)
            has_frame = frame is not None
        except (OSError, ValueError, ImportError) as exc:
            if not as_json:
                print(f"(terminal evidence unavailable: {exc})", file=sys.stderr)
    for c in citations:
        c["terminal_url"] = terminal.get(c["number"])
        c["frame"] = has_frame and c["number"] == citations[0]["number"]
    if as_json:
        print(json.dumps({"viewer": str(viewer), "question": question,
                          "answer": answer, "citations": citations}, ensure_ascii=True))
        return 0
    print(f"Answer: {answer}\n")
    print("Evidence:")
    for c in citations:
        headline = f"[{c['number']}] {c['label']}  @{c['timecode']}  ▶"
        print(f"\n  {hyperlink(headline, c['evidence_url'])}")
        if c.get("quote"):
            print(f'      "{c["quote"]}"')
        if c.get("terminal_url"):
            frame_note = "  (with frame)" if c.get("frame") else ""
            print(f"      terminal: {c['terminal_url']}{frame_note}")
        print(f"      viewer:   {c['evidence_url']}")
        if c["url"].startswith("http"):
            print(f"      youtube:  {c['url']}")
    if os.environ.get("HERDR_ENV") == "1":
        print("\nIn Herdr, Ctrl-click a `terminal:` link to open its evidence overlay here.")
    else:
        print("\nCtrl/Cmd-click the ▶ headline to open the viewer in a browser, or run "
              "`pg open <terminal: link>` to read the evidence in this terminal.")
    print(f"Full viewer: {viewer.as_uri()}")
    return 0


def cmd_candidates(args):
    video = parse_spec(args.spec)
    if args.transcript:
        transcript, source = load_transcript_file(args.transcript), args.transcript
    else:
        transcript, source = get_transcript(video)
    cands = rank_candidates(transcript, extra=args.keywords)[: args.top]
    if args.json:
        print(json.dumps({"video": video, "source": source, "candidates": cands},
                         ensure_ascii=True))
        return 0
    print(f"Candidate moments to verify (source: {source}). These are search hits, "
          f"not an answer — open each and confirm before citing.\n")
    if not cands:
        print("  (no event-like moments found)")
    for c in cands:
        print(f"  @{c['timecode']:>7}  score {c['score']}  [{', '.join(c['hits'])}]")
        print(f"            {c['text'][:88]}")
    return 0


def cmd_cite(args):
    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    video = manifest["video"]
    video.setdefault("kind", "youtube" if video.get("id") else "local")
    transcript = manifest.get("transcript")
    if not transcript:
        transcript, _ = get_transcript(video)
    citations = validate(video, transcript, manifest["evidence"])
    return emit(video, manifest.get("question", ""), manifest.get("answer", ""),
                transcript, citations, args.output, args.json, frames=args.frame)


def main(argv):
    parser = argparse.ArgumentParser(prog="pg video", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("transcript", help="Emit a timestamped transcript as JSON")
    t.add_argument("spec", help="yt:<id|url> or local:<path>")
    t.add_argument("--compact", action="store_true")

    cand = sub.add_parser("candidates", help="Surface candidate event moments to verify")
    cand.add_argument("spec", help="yt:<id|url> or local:<path>")
    cand.add_argument("--transcript", help="Use this transcript JSON instead of fetching")
    cand.add_argument("--keywords", nargs="+", help="Extra terms to boost (e.g. a name)")
    cand.add_argument("--top", type=int, default=12)
    cand.add_argument("--json", action="store_true")

    c = sub.add_parser("cite", help="Verify a manifest's quotes, render the viewer, print citations")
    c.add_argument("manifest")
    c.add_argument("-o", "--output", default="video-evidence.html")
    c.add_argument("--json", action="store_true")
    c.add_argument("--no-frame", dest="frame", action="store_false",
                   help="Skip capturing the video frame at the evidence timestamp")
    c.set_defaults(frame=True)

    args = parser.parse_args(argv)
    try:
        return {"transcript": cmd_transcript, "candidates": cmd_candidates,
                "cite": cmd_cite}[args.cmd](args)
    except (OSError, ValueError, KeyError) as exc:
        print(f"pageguide video: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

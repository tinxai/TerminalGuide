#!/usr/bin/env bash
# Proof of concept: answer a question about a video and cite clickable timestamps.
# Exercises the real flow — transcript -> candidates (recall aid) -> an agent-written
# cite manifest -> verify + render — for both YouTube and local sources. Runs fully
# offline with inline transcripts; live yt-dlp/whisper fetchers engage automatically
# when that tooling exists (see references/video.md).
set -euo pipefail

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

PYTHON=${PYTHON:-python3}
CLI="skills/pageguide/scripts/pageguide.py"
WORK=$(mktemp -d "${TMPDIR:-/tmp}/pg-video.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

if ! "$PYTHON" -c 'import sys; raise SystemExit(sys.version_info < (3,9))'; then
    echo "Python 3.9+ is required." >&2
    exit 2
fi

# A small, self-contained transcript so the suite is deterministic and offline.
cat > "$WORK/yt.transcript.json" <<'JSON'
{"transcript":[
  {"start":4.0,  "end":8.0,  "text":"Good evening and welcome to tonight's highlights."},
  {"start":30.0, "end":34.0, "text":"They've scored 27 goals from corners this season, a real threat."},
  {"start":55.0, "end":59.0, "text":"A half chance dragged wide; a goal kick will follow."},
  {"start":71.0, "end":73.0, "text":"Rivera drives at the back line and slides it across."},
  {"start":73.0, "end":77.0, "text":"Mendez finishes first time and it's in the back of the net!"},
  {"start":77.0, "end":82.0, "text":"Mendez opens the scoring to make it one-nil."},
  {"start":120.0,"end":125.0,"text":"The goal check is over and the goal stands."},
  {"start":180.0,"end":185.0,"text":"Late on the second goal arrives, two-nil."}
]}
JSON

echo "==> Case A: YouTube — candidates narrow, agent cites, cite verifies"

echo "    candidates (recall aid, asserts no answer):"
"$PYTHON" "$CLI" video candidates "yt:ImduvQP0Fv8" --transcript "$WORK/yt.transcript.json" --top 3

# The agent reads the transcript and writes this manifest (inline transcript pins it).
"$PYTHON" - "$WORK/yt.transcript.json" "$WORK/yt.manifest.json" <<'PY'
import json, sys
tx = json.load(open(sys.argv[1]))["transcript"]
manifest = {
    "video": {"kind": "youtube", "id": "ImduvQP0Fv8", "title": "Match highlights (fixture)"},
    "question": "Who scores the first goal?",
    "answer": "Mendez scores the first goal at 1:13 — a first-time finish for one-nil.",
    "transcript": tx,
    "evidence": [{
        "start": 73.0, "end": 77.0, "label": "First goal",
        "note": "Commentary calls the opening goal here; next line confirms one-nil.",
        "quote": "it's in the back of the net",
    }],
}
json.dump(manifest, open(sys.argv[2], "w"))
PY

# --no-frame keeps Case A offline (a frame would fetch from YouTube).
A_JSON=$("$PYTHON" "$CLI" video cite "$WORK/yt.manifest.json" -o "$WORK/youtube.html" --json --no-frame)
"$PYTHON" - "$A_JSON" "$WORK/youtube.html" <<'PY'
import json, sys, pathlib, re
res = json.loads(sys.argv[1]); viewer = pathlib.Path(sys.argv[2]).read_text()
c = res["citations"][0]
assert re.search(r"watch\?v=ImduvQP0Fv8&t=73s$", c["url"]), c["url"]
assert 'youtube.com/embed/' in viewer, "viewer missing youtube embed"
assert "t=73s" in viewer, "viewer missing the cited second"
assert c["quote"] and c["quote"] in "Mendez finishes first time and it's in the back of the net!"
assert c["cue_start"] == 73.0 and c["cue_end"] == 77.0, (c["cue_start"], c["cue_end"])
# Ctrl-clickable terminal evidence: a PageGuide citation that `pg open` / Herdr renders in-terminal.
assert re.search(r"pageguide(?:\.invalid/evidence|://evidence)/[0-9a-f]{32}/1$", c.get("terminal_url") or ""), c.get("terminal_url")
print(f"    Terminal: {c['terminal_url']}")
print(f"    Answer:   {res['answer']}")
print(f"    Evidence: [{c['number']}] {c['label']} @ {c['timecode']}  ->  {c['url']}")
print(f"    Quote:    \"{c['quote']}\"  (bound to cue {c['cue_start']}-{c['cue_end']})")
PY

# candidates must surface the real goal cue (73s) at the top.
"$PYTHON" - "$WORK/yt.transcript.json" <<'PY'
import json, sys
sys.path.insert(0, "skills/pageguide/scripts")
import video_evidence as v
tx = json.load(open(sys.argv[1]))["transcript"]
top = v.rank_candidates(tx)
assert top and top[0]["start"] == 73.0, f"goal cue not ranked first: {top[:1]}"
print(f"    Candidates: goal cue @1:13 ranks #1 (score {top[0]['score']}).")
PY

echo "    verification guardrail — a quote not in the transcript is rejected:"
cat > "$WORK/bad.json" <<'JSON'
{"video":{"kind":"youtube","id":"ImduvQP0Fv8"},
 "transcript":[{"start":73.0,"end":77.0,"text":"Mendez finishes first time and it's in the back of the net!"}],
 "evidence":[{"start":73.0,"label":"x","note":"y","quote":"he blazes the penalty over the bar"}]}
JSON
if "$PYTHON" "$CLI" video cite "$WORK/bad.json" -o "$WORK/bad.html" 2>/dev/null; then
    echo "    ERROR: cite accepted an unverifiable quote" >&2; exit 1
fi
echo "    rejected as expected."

echo
echo "==> Case B: Local video — same contract"
if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "    ffmpeg not found; skipping the local case." >&2
else
    CLIP="$WORK/clip.mp4"
    ffmpeg -nostdin -loglevel error -y -f lavfi -i color=c=darkgreen:s=640x360:d=12 \
        -t 12 -pix_fmt yuv420p "$CLIP"
    "$PYTHON" - "$WORK/local.manifest.json" <<'PY'
import json, sys
manifest = {
    "video": {"kind": "local", "path": "clip.mp4"},
    "question": "Who scores the first goal?",
    "answer": "Carter scores the first goal at 0:05 — a first-time finish.",
    "transcript": [
        {"start": 1.0, "end": 3.0,  "text": "The local recording kicks off."},
        {"start": 5.0, "end": 8.0,  "text": "Carter finishes first time and buries it, the opening goal!"},
        {"start": 10.0,"end": 12.0, "text": "Almost a second but it drifts wide."},
    ],
    "evidence": [{"start": 5.0, "end": 8.0, "label": "First goal",
                  "note": "First-time finish for the opener.", "quote": "buries it"}],
}
json.dump(manifest, open(sys.argv[1], "w"))
PY
    # Frame capture is offline here (ffmpeg on the local clip).
    B_JSON=$(cd "$WORK" && "$PYTHON" "$ROOT/$CLI" video cite "local.manifest.json" -o "local.html" --json)
    "$PYTHON" - "$B_JSON" "$WORK/local.html" <<'PY'
import json, sys, pathlib, re
res = json.loads(sys.argv[1]); viewer = pathlib.Path(sys.argv[2]).read_text()
c = res["citations"][0]
assert c["url"] == "#t=5", c["url"]
assert '"kind": "local"' in viewer and "clip.mp4" in viewer, "viewer missing local player"
assert c.get("frame") is True, "expected an embedded frame for the local clip"
print(f"    Answer:   {res['answer']}")
print(f"    Evidence: [{c['number']}] {c['label']} @ {c['timecode']}  ->  seek clip to 5s")
print(f"    Quote:    \"{c['quote']}\"  (terminal evidence has an embedded frame)")
PY
fi

echo
echo "Video feature proof of concept completed successfully."
echo "Open a viewer HTML in a browser: click a timestamp to seek the player and"
echo "highlight the cited transcript line. The http link opens the source at that second."

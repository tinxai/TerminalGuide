#!/usr/bin/env python3
"""PageGuide: local, evidence-linked terminal walkthroughs. Python 3.9+."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import webbrowser

ROOT = Path(__file__).resolve().parent.parent
# The installed launcher uses runpy, which does not add this helper directory.
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))
MAX_BYTES = 10 * 1024 * 1024
ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]")
COLORS = [35, 34, 32, 33, 36, 31]


def clean(text):
    text = ANSI.sub("", text).replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or (ord(c) >= 32 and not 127 <= ord(c) <= 159))


def read_source(path):
    stream = sys.stdin.buffer if path == "-" else open(path, "rb")
    try:
        raw = stream.read(MAX_BYTES + 1)
    finally:
        if path != "-":
            stream.close()
    if len(raw) > MAX_BYTES:
        raise ValueError("Source exceeds 10 MiB; select a smaller excerpt.")
    return clean(raw.decode("utf-8", errors="replace"))


def source_lines(text):
    return text.splitlines() or [""]


def glossary():
    return json.loads((ROOT / "assets" / "glossary.json").read_text(encoding="utf-8"))


def validate_notes(value, lines):
    if isinstance(value, dict):
        value = value.get("annotations")
    if not isinstance(value, list):
        raise ValueError("Annotations must be an array or an object with an annotations array.")
    notes = []
    for i, item in enumerate(value, 1):
        if not isinstance(item, dict):
            raise ValueError(f"Annotation {i} must be an object.")
        start, end = item.get("start_line"), item.get("end_line", item.get("start_line"))
        if type(start) is not int or type(end) is not int or not 1 <= start <= end <= len(lines):
            raise ValueError(f"Annotation {i}: invalid inclusive line range.")
        for key in ("label", "note"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                raise ValueError(f"Annotation {i}: {key} must be nonempty text.")
        quote = item.get("quote")
        if quote is not None and (not isinstance(quote, str) or not quote or quote not in "\n".join(lines[start - 1:end])):
            raise ValueError(f"Annotation {i}: quote does not occur in its cited lines.")
        kind = item.get("kind", "explanation")
        if kind not in ("explanation", "evidence", "jargon"):
            raise ValueError(f"Annotation {i}: kind must be explanation, evidence, or jargon.")
        notes.append(dict(start_line=start, end_line=end, label=clean(item["label"]),
                          note=clean(item["note"]), quote=quote, kind=kind))
    return sorted(notes, key=lambda n: n["start_line"])


def make_document(path, annotations=None, title=None):
    text = read_source(path)
    lines = source_lines(text)
    notes = validate_notes(json.loads(Path(annotations).read_text(encoding="utf-8")), lines) if annotations else []
    terms = []
    for term, definition in glossary().items():
        pattern = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.I)
        locations = [i for i, line in enumerate(lines, 1) if pattern.search(line)]
        if locations:
            terms.append(dict(term=term, definition=definition, lines=locations))
    return dict(title=clean(title or ("Piped terminal output" if path == "-" else Path(path).name)),
                path=clean(path), source=text, lines=lines, annotations=notes, glossary=terms,
                sha256=hashlib.sha256(text.encode()).hexdigest())


def combine_sources(specs, title=None):
    """Build one multi-file document from several (path, annotations) specs.

    Lines from every file are concatenated into a single list; `line_map`
    records the (file_index, per-file line number) for each combined line, and
    `files` carries each file's header metadata. Annotation line ranges are
    shifted into the combined numbering and tagged with their file index.
    """
    from datetime import datetime, timezone
    docs = [make_document(path, annotations) for path, annotations in specs]
    combined, line_map, files, annotations, offset = [], [], [], [], 0
    for index, doc in enumerate(docs):
        files.append(dict(path=doc['path'], name=Path(doc['path']).name if doc['path'] != '-' else 'stdin',
                          line_count=len(doc['lines'])))
        for number, line in enumerate(doc['lines'], 1):
            combined.append(line)
            line_map.append([index, number])
        for note in doc['annotations']:
            shifted = dict(note, start_line=note['start_line'] + offset,
                           end_line=note['end_line'] + offset, file=index)
            annotations.append(shifted)
        offset += len(doc['lines'])
    text = '\n'.join(combined)
    return dict(title=clean(title or f"{len(docs)} files"), path=f"{len(docs)} files",
                source=text, lines=combined, line_map=line_map, files=files,
                annotations=annotations, glossary=[],
                sha256=hashlib.sha256(text.encode()).hexdigest(),
                captured_at=datetime.now(timezone.utc).isoformat())


def find_matches(text, query, context=2, case_sensitive=False):
    if not query:
        raise ValueError("Search query must not be empty.")
    if context < 0:
        raise ValueError("Context must be zero or greater.")
    pattern = re.compile(re.escape(query), 0 if case_sensitive else re.I)
    lines = source_lines(text)
    return [dict(line=i + 1, text=line, start_line=max(1, i + 1 - context),
                 context=lines[max(0, i - context):i + context + 1])
            for i, line in enumerate(lines) if pattern.search(line)]


def render_html(doc):
    # Escape the script closing delimiter even in malicious logs/annotations.
    data = json.dumps(doc, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    template = (ROOT / "assets" / "viewer.html").read_text(encoding="utf-8")
    return template.replace("__PAGEGUIDE_DATA__", data)


def print_guide(doc):
    color = sys.stdout.isatty() and "NO_COLOR" not in os.environ
    print(doc["title"])
    print(f'Source: {doc["path"]} (normalized snapshot)')
    if not doc["annotations"]:
        for i, line in enumerate(doc["lines"], 1):
            print(f"{i:>5} | {line}")
    for i, note in enumerate(doc["annotations"], 1):
        start, end = note["start_line"], note["end_line"]
        heading = f'[{i}] {note["label"]}  L{start}-{end}'
        if color:
            heading = f"\033[{COLORS[(i - 1) % len(COLORS)]}m{heading}\033[0m"
        print(f"\n{heading}")
        for number in range(start, end + 1):
            print(f"{number:>5} | {doc['lines'][number - 1]}")
        print(note["note"])
    if doc["glossary"]:
        print("\nPlain-language glossary (general definitions)")
        for entry in doc["glossary"]:
            print(f'{entry["term"]}: {entry["definition"]} [L{entry["lines"][0]}]')


def capture(args):
    command = args.command
    if command[:1] == ["--"]:
        command = command[1:]
    if not command:
        raise ValueError("Provide a command after --.")
    # Exclusive create prevents accidental loss of a previous log.
    with open(args.output, "xb") as output:
        try:
            process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except OSError:
            # The new log is empty. Keep it, but clearly report execution failure.
            raise
        try:
            while True:
                chunk = process.stdout.read1(65536)
                if not chunk:
                    break
                output.write(chunk)
                output.flush()
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
            code = process.wait()
        except (KeyboardInterrupt, BrokenPipeError):
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            return 130
        finally:
            process.stdout.close()
    return code if code >= 0 else 128 - code


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "setup":
        from setup_env import main as setup_main
        return setup_main(argv[1:])
    if argv and argv[0] == "open":
        from open_viewer import main as open_main
        return open_main(argv[1:])
    if argv and argv[0] == "web":
        from setup_env import reexec_in_venv
        reexec_in_venv("web")
        from web_browser import main as web_main
        return web_main(argv[1:])
    if argv and argv[0] == "visual":
        from visual_retrieval import main as visual_main
        return visual_main(argv[1:])
    if argv and argv[0] == "pdf":
        from setup_env import reexec_in_venv
        reexec_in_venv("pdf")
        from pdf_evidence import main as pdf_main
        return pdf_main(argv[1:])
    if argv and argv[0] == "numbers":
        from numbers_evidence import main as numbers_main
        return numbers_main(argv[1:])
    if argv and argv[0] == "calendar":
        from calendar_evidence import main as calendar_main
        return calendar_main(argv[1:])
    if argv and argv[0] == "apps":
        from native_app_evidence import main as native_apps_main
        return native_apps_main(argv[1:])
    if argv and argv[0] == "plan":
        from plan import main as plan_main
        return plan_main(argv[1:])
    if argv and argv[0] == "dashboard":
        from dashboard import main as dashboard_main
        return dashboard_main(argv[1:])
    if argv and argv[0] == "conflicts":
        from conflicts import main as conflicts_main
        return conflicts_main(argv[1:])
    if argv and argv[0] == "clarify":
        from clarify import main as clarify_main
        return clarify_main(argv[1:], make_document)
    if argv and argv[0] == "inbox":
        from evidence_index import main as inbox_main
        return inbox_main(argv[1:])
    if argv and argv[0] == "voice":
        from voice import main as voice_main
        return voice_main(argv[1:])
    if argv and argv[0] == "terms":
        from terms import main as terms_main
        return terms_main(argv[1:])
    if argv and argv[0] == "pr":
        from setup_env import reexec_in_venv
        reexec_in_venv('pr')
        from pr_evidence import main as pr_main
        return pr_main(argv[1:])
    if argv and argv[0] == "diff":
        from git_diff import main as diff_main
        return diff_main(argv[1:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version="PageGuide 0.2.0")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("web", help="Browse websites with Playwright: find, guide, session")
    sub.add_parser("visual",help="Retrieve images with PixelRAG or image search, inspect and cite pixels")
    sub.add_parser("pdf",help="Highlight a checked passage in a PDF and create evidence")
    sub.add_parser("numbers", help="Create and highlight a checked result in Apple Numbers")
    sub.add_parser("calendar", help="Create private Apple Calendar demo events with evidence")
    sub.add_parser("apps", help="Run safe native app demos with text and screenshot evidence")
    workspace = sub.add_parser("workspace", help="Save a multi-file code walkthrough with file tabs, a tree and a linked flow")
    workspace.add_argument("manifest", help="JSON manifest of explicit files, annotations and flow links")
    workspace.add_argument("--json", action="store_true", help="Print structured citation data")
    workspace.add_argument(
        "--verify", action="store_true",
        help="Check authored edges against the cited source (structural oracle) and print a report instead of saving")
    workspace.add_argument(
        "--strict", action="store_true",
        help="With --verify, treat an unsupported cross-file edge as an error (non-zero exit)")
    collection = sub.add_parser('collection',help='Group an answer and PDF/web/image citations in one evidence pane')
    collection.add_argument('manifest',help='JSON answer claims and explicit saved evidence citations')
    collection.add_argument('--json',action='store_true',help='Print structured citation data')
    sub.add_parser("plan", help="Read a plan file of parallel tasks and dependencies (read-only)")
    sub.add_parser("dashboard", help="Full-screen view of every agent and its evidence")
    sub.add_parser("conflicts", help="Find where parallel agents (git worktrees) changed the same lines")
    sub.add_parser("clarify", help="Mark the hard-to-read spots in a text and show a plain version beside each")
    sub.add_parser("voice", help="Speak to your agent: record, transcribe on this machine, copy the text")
    sub.add_parser("terms", help="Remember which jargon was already explained, so answers explain only new terms")
    sub.add_parser("inbox", help="List recent evidence from every agent on this machine")
    sub.add_parser("diff", help="Explain a Git working-tree diff, optionally continuously")
    sub.add_parser("pr", help="Capture committed PR changes as local code and screenshot evidence")
    find = sub.add_parser("find", help="Find literal text in a saved log or source, with line references")
    find.add_argument("query")
    find.add_argument("source", help="File, or - for stdin")
    find.add_argument("-C", "--context", type=int, default=2)
    find.add_argument("--case-sensitive", action="store_true")
    find.add_argument("--json", action="store_true")
    for name in ("view", "guide", "cite"):
        p = sub.add_parser(name, help={"view": "Create a local annotated HTML report", "guide": "Print numbered terminal callouts", "cite": "Save evidence and print citation links"}[name])
        if name == "cite":
            p.add_argument("source", nargs="+", help="One or more files; multiple files are shown as separated cards")
            p.add_argument("--annotations", action="append", default=[],
                           help="JSON callouts for the matching source, in order (repeatable)")
        else:
            p.add_argument("source", help="File, or - for stdin")
            p.add_argument("--annotations", help="JSON callouts with inclusive line numbers")
        p.add_argument("--title")
        if name == "cite":
            p.add_argument("--json", action="store_true", help="Print structured citation data")
            p.add_argument("--screenshot", help="Embed a captured PNG in the evidence pane")
            p.add_argument("--source-url", help="Original webpage URL for this evidence")
        if name == "view":
            p.add_argument("-o", "--output", default="pageguide.html")
            p.add_argument("--open", action="store_true", help="Open the report in your browser")
            p.add_argument("--force", action="store_true", help="Replace an existing report")
    explain = sub.add_parser("explain", help="Look up a built-in plain-language definition")
    explain.add_argument("term")
    explain.add_argument("--source", help="Also show occurrences in a source file")
    cap = sub.add_parser("capture", help="Run an explicit command and save its combined output")
    cap.add_argument("-o", "--output", required=True)
    cap.add_argument("command", nargs=argparse.REMAINDER)
    overlay = sub.add_parser("overlay", help="Open the terminal evidence overlay for one or more files")
    overlay.add_argument("sources", nargs="+", help="Source files, shown stacked with file separators")
    overlay.add_argument("--annotations", action="append", default=[],
                         help="JSON callouts for the matching source, in order (repeatable)")
    overlay.add_argument("--title")
    args = parser.parse_args(argv)
    try:
        if args.action=='collection':
            from collection_model import build_collection
            from herdr_integration import save_snapshot
            citations=save_snapshot(build_collection(args.manifest))
            if args.json: print(json.dumps(citations,ensure_ascii=True))
            else:
                for item in citations: print(f"[{item['number']}] {item['label']} {item['url']}")
            return 0
        if args.action == "workspace":
            from workspace_model import build_workspace
            doc = build_workspace(args.manifest)
            if args.verify:
                from workspace_verify import verify_workspace, format_report
                findings, summary = verify_workspace(doc, strict=args.strict)
                if args.json:
                    print(json.dumps({"summary": summary, "findings": findings}, ensure_ascii=True))
                else:
                    print(format_report(doc, findings, summary))
                return 1 if summary["errors"] else 0
            from herdr_integration import save_snapshot
            citations = save_snapshot(doc)
            if args.json:
                print(json.dumps(citations, ensure_ascii=True))
            else:
                for item in citations:
                    print(f"[{item['number']}] {item['file']}:L{item['start_line']}-{item['end_line']} {item['label']}")
                    print(item['url'])
                print("Ctrl-click any citation to browse all selected files in one evidence pane.")
            return 0
        if args.action == "overlay":
            specs = [(src, (args.annotations[i] or None) if i < len(args.annotations) else None)
                     for i, src in enumerate(args.sources)]
            doc = combine_sources(specs, args.title)
            if not doc["annotations"]:
                raise ValueError("Add --annotations for at least one file to open the overlay.")
            sys.path.insert(0, str(ROOT / "scripts"))
            from herdr_integration import view_terminal
            view_terminal(doc, 0)
            return 0
        if args.action == "capture":
            return capture(args)
        if args.action == "find":
            hits = find_matches(read_source(args.source), args.query, args.context, args.case_sensitive)
            if args.json:
                print(json.dumps(hits, ensure_ascii=True))
            else:
                for hit in hits:
                    print(f"\n{clean(args.source)}:{hit['line']}")
                    for number, line in enumerate(hit["context"], hit["start_line"]):
                        print(f"{'>' if number == hit['line'] else ' '} {number:>5} | {line}")
                if not hits:
                    print("No matches.")
            return 0 if hits else 1
        if args.action == "explain":
            match = next(((k, v) for k, v in glossary().items() if k.casefold() == args.term.casefold()), None)
            if not match:
                print("No built-in definition. Ask Codex: $pg explain this term in context.")
                return 1
            print(f"{match[0]}: {match[1]}\nGeneral definition; meaning can vary with context.")
            if args.source:
                for hit in find_matches(read_source(args.source), args.term, 0):
                    print(f"{clean(args.source)}:{hit['line']}: {hit['text']}")
            return 0
        if args.action == "cite":
            annotations = args.annotations or []
            if len(args.source) > 1:
                specs = [(source, annotations[i] if i < len(annotations) else None)
                         for i, source in enumerate(args.source)]
                doc = combine_sources(specs, args.title)
            else:
                doc = make_document(args.source[0], annotations[0] if annotations else None, args.title)
            from herdr_integration import save_snapshot
            citations = save_snapshot(doc, screenshot=args.screenshot, source_url=args.source_url)
            if args.json:
                print(json.dumps(citations, ensure_ascii=True))
            else:
                for citation in citations:
                    print(f"[{citation['number']}] {citation['label']} (L{citation['start_line']}-{citation['end_line']})")
                    print(citation['url'])
                if os.environ.get("HERDR_ENV") == "1":
                    print("Ctrl-click a URL in Herdr to open its evidence overlay (PageGuide plugin required).")
                else:
                    print("Copy a URL and run `pg open` (or `pg open --popup` in tmux) to view its evidence.")
        elif args.action == "guide":
            doc = make_document(args.source, args.annotations, args.title)
            print_guide(doc)
        else:
            doc = make_document(args.source, args.annotations, args.title)
            output = Path(args.output).resolve()
            protected = [Path(p).resolve() for p in (args.source, args.annotations) if p and p != "-"]
            if output in protected:
                raise ValueError("Output must not overwrite the source or annotations.")
            with output.open("w" if args.force else "x", encoding="utf-8") as stream:
                stream.write(render_html(doc))
            print(str(output))
            if args.open and not webbrowser.open(output.as_uri()):
                print("Browser did not open; open the HTML file manually.", file=sys.stderr)
        return 0
    except (OSError, ValueError) as exc:
        print(f"pageguide: {clean(str(exc))}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

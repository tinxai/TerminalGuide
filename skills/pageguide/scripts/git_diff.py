#!/usr/bin/env python3
"""Continuously explain a Git working-tree diff with OpenCode."""
import argparse
import difflib
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import time


MAX_DIFF_BYTES = 2 * 1024 * 1024
EVIDENCE_COLORS = [35, 34, 32, 33, 36, 31]
EVIDENCE_REFERENCE_COLOR = 33
_OPENCODE_TEMP = {}
_FALLBACK_MODEL = {}
LINE_REFERENCE_RE = re.compile(r"\(L([1-9][0-9]*)(?:\s*[-–]\s*L?([1-9][0-9]*))?\)")
FILE_PATH_RE = re.compile(
    r"(?<![\w./-])(?:(?:[\w.-]+/)+[\w.-]+|[\w.-]+\.[A-Za-z0-9]+)(?![\w./-])")
CHANGE_COUNT_RE = re.compile(r"(?<!\w)([+-])(\d+)(?!\w)")


def run_git(root, *args, check=True):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    if check and result.returncode:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise ValueError(message or "Git command failed.")
    return result


def repository_root(directory):
    result = run_git(directory, "rev-parse", "--show-toplevel")
    return Path(result.stdout.decode().strip())


def _untracked_patch(root, paths):
    sections = []
    for relative in paths:
        path = root / relative
        try:
            if path.is_symlink():
                sections.append(f"diff --git a/{relative} b/{relative}\nnew symbolic link -> {os.readlink(path)}\n")
                continue
            if path.stat().st_size > MAX_DIFF_BYTES:
                sections.append(f"diff --git a/{relative} b/{relative}\nnew file (larger than 2 MiB)\n")
                continue
            raw = path.read_bytes()
        except OSError:
            continue
        if b"\0" in raw[:8192]:
            sections.append(f"diff --git a/{relative} b/{relative}\nnew file (binary)\n")
            continue
        text = raw.decode("utf-8", errors="replace").splitlines(keepends=True)
        sections.append(f"diff --git a/{relative} b/{relative}\n")
        sections.extend(difflib.unified_diff([], text, fromfile="/dev/null",
                                             tofile=f"b/{relative}"))
    return "".join(sections)


def git_snapshot(root, paths=None):
    pathspec = ["--", *(paths or [])]
    diff = run_git(root, "diff", "--no-ext-diff", "--no-color", "--find-renames",
                   *pathspec)
    raw = diff.stdout
    untracked = run_git(root, "ls-files", "--others", "--exclude-standard", "-z", *pathspec)
    names = [item.decode("utf-8", errors="surrogateescape")
             for item in untracked.stdout.split(b"\0") if item]
    text = raw.decode("utf-8", errors="replace") + _untracked_patch(root, names)
    encoded = text.encode("utf-8")
    if len(encoded) > MAX_DIFF_BYTES:
        text = encoded[:MAX_DIFF_BYTES].decode("utf-8", errors="ignore")
        text += "\n[PageGuide truncated this diff at 2 MiB.]\n"
    return text


def numbered(text):
    return "\n".join(f"{number:>6} | {line}" for number, line in enumerate(text.splitlines(), 1)) + "\n"


def analysis_prompt():
    return "Summarize the attached diff according to your instructions."


def opencode_temp_dir(executable):
    if executable not in _OPENCODE_TEMP:
        result = subprocess.run([executable, "debug", "paths", "tmp"],
                                capture_output=True, text=True)
        if result.returncode or not result.stdout.strip():
            raise ValueError(result.stderr.strip() or "Could not locate OpenCode temporary storage.")
        path = Path(result.stdout.strip()).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        _OPENCODE_TEMP[executable] = path
    return _OPENCODE_TEMP[executable]


def fast_authenticated_model(executable):
    if executable in _FALLBACK_MODEL:
        return _FALLBACK_MODEL[executable]
    auth = subprocess.run([executable, "auth", "list"], capture_output=True, text=True)
    models = subprocess.run([executable, "models"], capture_output=True, text=True)
    if auth.returncode or models.returncode:
        return None
    providers = {line.split()[0].casefold() for line in auth.stdout.splitlines() if line.split()}
    candidates = [line.strip() for line in models.stdout.splitlines()
                  if "/" in line and line.split("/", 1)[0].casefold() in providers]
    if not candidates:
        return None
    priorities = ("codex-spark", "ultrafast", "sol-fast", "fast", "mini", "small", "haiku")
    selected = next((item for key in priorities for item in candidates
                     if key in item.casefold()), candidates[0])
    _FALLBACK_MODEL[executable] = selected
    return selected


def explain(root, diff, model=None, executable="opencode"):
    if not shutil.which(executable):
        raise ValueError(f"{executable!r} is not on PATH.")
    with tempfile.TemporaryDirectory(prefix="pageguide-diff-",
                                     dir=opencode_temp_dir(executable)) as temp:
        # Resolve macOS /var -> /private/var so OpenCode's location identity and
        # agent discovery use the same canonical directory.
        temp_path = Path(temp).resolve()
        attachment = temp_path / "changes.diff"
        attachment.write_text(numbered(diff), encoding="utf-8")
        initialized = subprocess.run(["git", "init", "-q", str(temp_path)],
                                     capture_output=True, text=True)
        if initialized.returncode:
            raise ValueError(initialized.stderr.strip() or "Could not initialize isolated summarizer.")
        command = [executable, "run", "--agent", "pageguide-diff",
                   "--file", str(attachment), "--title", "PageGuide semantic diff"]
        automatic_model = None if model else fast_authenticated_model(executable)
        selected_model = model or automatic_model
        if selected_model:
            command.extend(["--model", selected_model])
        command.append(analysis_prompt())
        # The global PageGuide agent has one model step and no tools. This empty
        # location also prevents project instructions from expanding the request.
        result = subprocess.run(command, cwd=temp_path, capture_output=True, text=True)
        if result.returncode and automatic_model:
            # If an advertised fast model is temporarily unavailable, retry with
            # the user's normal OpenCode default rather than failing the watcher.
            model_index = command.index("--model")
            del command[model_index:model_index + 2]
            result = subprocess.run(command, cwd=temp_path, capture_output=True, text=True)
        if result.returncode:
            raise ValueError(result.stderr.strip() or result.stdout.strip() or
                             "OpenCode analysis failed.")
        return result.stdout.strip()


def one_paragraph(text):
    """Keep model output compact even if it adds accidental blank lines."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    ignored = ("#", "no tools were used", "i did not use tools")
    lines = [line for line in lines if not line.casefold().startswith(ignored)]
    return " ".join(lines).replace("**", "").replace("`", "").strip()


def clean_explanation(text):
    """Keep a model-authored change list while removing common wrappers."""
    cleaned = []
    ignored = ("no tools were used", "i did not use tools")
    for raw in text.splitlines():
        line = raw.strip().replace("**", "").replace("`", "")
        if not line or line == "```" or line.casefold().startswith(ignored):
            continue
        if line.startswith("#"):
            line = line.lstrip("#").strip()
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def complete_change_list(explanation, diff):
    """Guarantee a cited bullet for every file even if the model omits one."""
    cleaned = clean_explanation(explanation)
    lines = numbered(diff).splitlines() or [""]
    files = evidence_ranges(lines)
    references = cited_ranges(cleaned, len(lines))
    additions = []
    for start, end, path in files:
        if not any(start <= cited_start <= cited_end <= end
                   for cited_start, cited_end in references):
            reference = f"L{start}" if start == end else f"L{start}-L{end}"
            additions.append(f"- {path}: changed in the current Git diff ({reference})")
    body = [line for line in cleaned.splitlines()
            if line.casefold().rstrip(":") != "changes"]
    return "\n".join(["CHANGES", *body, *additions])


def evidence_ranges(lines):
    starts = [index for index, line in enumerate(lines, 1)
              if re.match(r"^\s*\d+ \| diff --git ", line)]
    if not starts:
        return [(1, len(lines), "Working-tree diff")]
    ranges = []
    for index, start in enumerate(starts):
        end = starts[index + 1] - 1 if index + 1 < len(starts) else len(lines)
        header = lines[start - 1].split("| diff --git ", 1)[-1]
        target = header.split(" b/", 1)[-1] if " b/" in header else header
        ranges.append((start, end, target))
    return ranges


def diff_sections(diff):
    """Split a collected patch into stable per-file sections."""
    sections = {}
    current_label = None
    current_lines = []
    for line in diff.splitlines(keepends=True):
        if line.startswith("diff --git "):
            if current_label is not None:
                sections[current_label] = "".join(current_lines)
            header = line.removesuffix("\n").split("diff --git ", 1)[-1]
            current_label = header.split(" b/", 1)[-1] if " b/" in header else header
            current_lines = [line]
        elif current_label is not None:
            current_lines.append(line)
    if current_label is not None:
        sections[current_label] = "".join(current_lines)
    return sections


def changed_sections(previous, current):
    """Return changed current sections plus files that became clean."""
    before = diff_sections(previous or "")
    after = diff_sections(current or "")
    changed = [(path, patch) for path, patch in after.items()
               if before.get(path) != patch]
    for path in before.keys() - after.keys():
        changed.append((path, f"diff --git a/{path} b/{path}\n"
                              "[This file left the watched unstaged diff; it was staged or reverted.]\n"))
    return changed


def cited_ranges(explanation, line_count):
    """Return unique, valid diff-line citations in their first-seen order."""
    found = []
    seen = set()
    for match in LINE_REFERENCE_RE.finditer(explanation):
        start = int(match.group(1))
        end = int(match.group(2) or start)
        key = (start, end)
        if start <= end <= line_count and key not in seen:
            found.append(key)
            seen.add(key)
    return found


def file_at_line(file_ranges, line):
    for start, end, label in file_ranges:
        if start <= line <= end:
            return label
    return "working-tree diff"


def explanation_for_range(explanation, start, end):
    """Return only the bullet that cites this annotation's exact range."""
    for line in clean_explanation(explanation).splitlines():
        for match in LINE_REFERENCE_RE.finditer(line):
            cited = (int(match.group(1)), int(match.group(2) or match.group(1)))
            if cited == (start, end):
                return line[2:].strip() if line.startswith(("- ", "• ")) else line
    reference = f"L{start}" if start == end else f"L{start}-L{end}"
    return f"Change supported by {reference}."


def diff_change_counts(lines, start, end):
    """Count actual added/deleted patch lines in an inclusive evidence range."""
    additions = deletions = 0
    for numbered_line in lines[start - 1:end]:
        payload = numbered_line.split(" | ", 1)[-1]
        if payload.startswith("+") and not payload.startswith("+++"):
            additions += 1
        elif payload.startswith("-") and not payload.startswith("---"):
            deletions += 1
    return additions, deletions


def save_evidence(root, diff, explanation):
    from herdr_integration import save_snapshot
    source = numbered(diff)
    lines = source.splitlines() or [""]
    files = evidence_ranges(lines)
    references = cited_ranges(explanation, len(lines))
    if references:
        specs = [(start, end, file_at_line(files, start)) for start, end in references]
    else:
        # A malformed or missing model citation should not make the diff
        # uninspectable. Fall back to one broad annotation per changed file.
        specs = files
    annotations = []
    for start, end, label in specs:
        reference = f"L{start}" if start == end else f"L{start}-L{end}"
        annotations.append(dict(start_line=start, end_line=end,
                                label=f"{reference}: {label}",
                                note=explanation_for_range(explanation, start, end),
                                quote=lines[start - 1], kind="evidence"))
    doc = dict(title="Semantic Git diff", path=str(root), source=source, lines=lines,
               annotations=annotations,
               glossary=[], sha256=hashlib.sha256(source.encode()).hexdigest())
    citations = save_snapshot(doc)
    for citation, (start, end, label) in zip(citations, specs):
        citation["reference"] = (start, end)
        citation["file"] = label
        citation["additions"], citation["deletions"] = diff_change_counts(
            lines, start, end)
    return citations


def evidence_link(citation, index, enabled):
    name = citation.get("label", "Evidence")
    label = f"[{index} {name}]"
    if not enabled:
        return f"{label} {citation['url']}"
    color = EVIDENCE_COLORS[(index - 1) % len(EVIDENCE_COLORS)]
    return (f"\033[1;{color}m\033]8;;{citation['url']}\033\\{label}"
            f"\033]8;;\033\\\033[0m")


def terminal_link(text, url, color):
    return (f"\033[1;{color}m\033]8;;{url}\033\\{text}"
            f"\033]8;;\033\\\033[0m")


def link_evidence_references(explanation, citations, enabled):
    """Make every valid inline (Lx-Ly) reference open its exact annotation."""
    by_range = {tuple(citation.get("reference", ())): (index, citation)
                for index, citation in enumerate(citations, 1)}

    def replace(match):
        key = (int(match.group(1)), int(match.group(2) or match.group(1)))
        linked = by_range.get(key)
        if not enabled or linked is None:
            return match.group(0)
        _, citation = linked
        return terminal_link(match.group(0), citation["url"], EVIDENCE_REFERENCE_COLOR)

    return LINE_REFERENCE_RE.sub(replace, explanation)


def append_change_counts(line, citations):
    by_range = {tuple(citation.get("reference", ())): citation for citation in citations}
    additions = deletions = 0
    found = set()
    for match in LINE_REFERENCE_RE.finditer(line):
        key = (int(match.group(1)), int(match.group(2) or match.group(1)))
        if key in found or key not in by_range:
            continue
        found.add(key)
        additions += by_range[key].get("additions", 0)
        deletions += by_range[key].get("deletions", 0)
    return f"{line}  +{additions} -{deletions}" if found else line


def highlight_change_counts(line):
    def replace(match):
        color = 32 if match.group(1) == "+" else 31
        return f"\033[1;{color}m{match.group(0)}\033[0m"
    return CHANGE_COUNT_RE.sub(replace, line)


def render_explanation(explanation, citations, enabled, width=None):
    """Render an uncluttered, indented list with evidence links kept inline."""
    width = width or shutil.get_terminal_size((100, 24)).columns
    width = max(40, width - 4)
    rendered = []
    for line in clean_explanation(explanation).splitlines():
        if line.casefold().rstrip(":") == "changes":
            heading = "◆ CHANGES"
            if enabled:
                heading = f"\033[1;32m{heading}\033[0m"
                rule = "\033[90m──────────\033[0m"
            else:
                rule = "──────────"
            rendered.extend([heading, rule, ""])
            continue
        content = line[2:].strip() if line.startswith(("- ", "• ")) else line
        content = append_change_counts(content, citations)
        wrapped = textwrap.wrap(content, width=width, initial_indent="  • ",
                                subsequent_indent="    ", break_long_words=False,
                                break_on_hyphens=False) or ["  •"]
        for visual_line in wrapped:
            if enabled:
                visual_line = FILE_PATH_RE.sub(
                    lambda match: f"\033[36m{match.group(0)}\033[0m", visual_line)
                visual_line = highlight_change_counts(visual_line)
            rendered.append(link_evidence_references(visual_line, citations, enabled))
        rendered.append("")
    return "\n".join(rendered).rstrip()


def render(root, diff, explanation, citations=None, clear=True, phase="Change summary"):
    if clear and sys.stdout.isatty():
        print("\033[2J\033[H", end="")
    print(render_explanation(explanation, citations or [], sys.stdout.isatty()))
    print(flush=True)


def render_session_start(no_clear=False):
    if not no_clear and sys.stdout.isatty():
        print("\033[2J\033[H", end="")


def summarize(root, diff, args, phase, clear=False):
    if diff.strip():
        explanation = complete_change_list(
            explain(root, diff, args.model, args.opencode), diff)
        citations = save_evidence(root, diff, explanation)
    else:
        explanation, citations = "Working tree is clean.", None
    render(root, diff, explanation, citations, clear=clear, phase=phase)
    return explanation, citations


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", default=".", help="Repository or subdirectory")
    parser.add_argument("--watch", action="store_true", help="Keep watching (default is one analysis)")
    parser.add_argument("--once", action="store_true", help="Analyze once; useful in scripts")
    parser.add_argument("--debounce", type=float, default=1.0, help="Seconds changes must stay stable")
    parser.add_argument("--interval", type=float, default=0.5, help="Polling interval in seconds")
    parser.add_argument("--model", help="OpenCode model, for example provider/model#variant")
    parser.add_argument("--opencode", default=os.environ.get("PAGEGUIDE_OPENCODE", "opencode"),
                        help="OpenCode executable (or PAGEGUIDE_OPENCODE)")
    parser.add_argument("--no-clear", action="store_true",
                        help="Append change lists instead of replacing the terminal view")
    parser.add_argument("--path", action="append", default=[], help="Limit diff to a path (repeatable)")
    args = parser.parse_args(argv)
    if args.debounce < 0 or args.interval <= 0:
        parser.error("--debounce must be nonnegative and --interval must be positive")
    if args.watch and args.once:
        parser.error("choose either --watch or --once")
    try:
        root = repository_root(args.directory)
        detected = None
        pending = None
        changed_at = 0.0
        if args.watch:
            render_session_start(args.no_clear)
        while True:
            current = git_snapshot(root, args.path)
            now = time.monotonic()
            if current != pending:
                pending, changed_at = current, now
            stable = now - changed_at >= args.debounce
            if stable and pending != detected:
                if args.watch:
                    summarize(root, pending, args, "Current Git diff",
                              clear=not args.no_clear and sys.stdout.isatty())
                detected = pending
            if not args.watch and stable:
                summarize(root, pending, args, "Summary",
                          clear=not args.no_clear and sys.stdout.isatty())
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 130
    except (OSError, ValueError) as exc:
        print(f"pageguide diff: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

"""Structural verify pass (an oracle) for source-linked PageGuide diagrams.

Zero dependency, standard library only.

The *evidence* layer is already sound: ``validate_notes`` checks that every
annotation quote occurs inside its cited line range, so each node is grounded in
real source. What nothing checks today is the *graph* — whether the authored
edges are supported by that source, or whether a real relationship is missing.
This pass fills that gap, in the spirit of pstack's /statechart: an oracle names
the problem and points at the evidence; the renderer only shows where.

Scope decision
--------------
A PageGuide diagram is an architecture / data-flow map, not a call graph. Many
edges are *intra-file* pipeline steps (the author sequences stages inside one
module); expecting a code call for those would be wrong. So soundness and
completeness are checked at the level where the question is answerable:
**cross-file relationships** — does the source file actually import or reference
the target file's module or symbols?

Findings are warnings by default (``--strict`` can promote soundness misses to
errors). Warnings never fail the build; errors set a non-zero exit code.
"""
from __future__ import annotations

import re
from pathlib import PurePosixPath

_DEFCLASS = re.compile(r"^[ \t]*(?:async[ \t]+def|def|class)[ \t]+([A-Za-z_]\w*)", re.M)


def _module(path: str) -> str:
    return PurePosixPath(path).stem


def _files_by_path(doc):
    return {f["path"]: f for f in doc["files"]}


def _step_by_id(doc):
    return {s["id"]: s for s in doc["flow"]}


def _annotation(files_by_path, file_path, ann_id):
    for ann in files_by_path.get(file_path, {}).get("annotations", []):
        if ann["id"] == ann_id:
            return ann
    return None


def _public(name: str) -> bool:
    """Ignore private/dunder names (``__init__``, ``_helper``): they are shared by
    almost every class and cause cross-talk between unrelated files."""
    return bool(name) and not name.startswith("_")


def _target_symbols(files_by_path, step):
    """Symbols the target 'exports': public def/class names inside its annotation
    range, plus its module name."""
    symbols = {_module(step["file"])}
    ann = _annotation(files_by_path, step["file"], step["annotation"])
    if ann:
        span = "\n".join(files_by_path[step["file"]]["lines"][ann["start_line"] - 1:ann["end_line"]])
        symbols.update(s for s in _DEFCLASS.findall(span) if _public(s))
    return {s for s in symbols if s}


def _source_references(source_text: str, module: str, symbols, module_only: bool = False) -> set:
    """Which of the target's names appear in the source file. When ``module_only``
    is set, only an explicit module import or ``module.`` qualifier counts — used
    for the stricter 'missing relationship' check, where a bare shared identifier
    is too weak a signal."""
    hits = set()
    if re.search(rf"\b(?:import|from)\b[^\n]*\b{re.escape(module)}\b", source_text) \
            or re.search(rf"\b{re.escape(module)}\.", source_text):
        hits.add(module)
    if module_only:
        return hits
    for sym in symbols:
        if sym == module or not _public(sym):
            continue
        if re.search(rf"\b{re.escape(sym)}\b", source_text):
            hits.add(sym)
    return hits


def verify_workspace(doc, strict: bool = False):
    """Return (findings, summary). Each finding is a dict with level/code/message
    and, where relevant, from/to step ids for the renderer to mark."""
    files_by_path = _files_by_path(doc)
    step_by_id = _step_by_id(doc)
    findings = []

    intra_file = 0
    cross_file = 0
    # --- 1. Edge soundness (cross-file) ---------------------------------------
    file_pair_has_edge = set()  # unordered frozenset({fileA, fileB})
    for edge in doc["edges"]:
        src, dst = step_by_id[edge["from"]], step_by_id[edge["to"]]
        if src["file"] == dst["file"]:
            intra_file += 1
            continue
        cross_file += 1
        file_pair_has_edge.add(frozenset({src["file"], dst["file"]}))
        module = _module(dst["file"])
        symbols = _target_symbols(files_by_path, dst)
        refs = _source_references(files_by_path[src["file"]]["source"], module, symbols)
        if not refs:
            findings.append({
                "level": "error" if strict else "warn",
                "code": "edge-unsupported",
                "from": edge["from"], "to": edge["to"],
                "message": (f'[{edge["from"]}]->[{edge["to"]}] "{edge["label"]}": '
                            f"{src['file']} has no reference to {dst['file']} "
                            f"(module '{module}' or its symbols {sorted(symbols) or '[]'})"),
            })

    # --- 2. Edge completeness (cross-file references with no edge) -------------
    seen_pair = set()
    for a_path, a_file in files_by_path.items():
        for b_path, b_file in files_by_path.items():
            if a_path == b_path:
                continue
            key = frozenset({a_path, b_path})
            if key in seen_pair or key in file_pair_has_edge:
                continue
            b_syms = {_module(b_path)}
            for ann in b_file["annotations"]:
                span = "\n".join(b_file["lines"][ann["start_line"] - 1:ann["end_line"]])
                b_syms.update(s for s in _DEFCLASS.findall(span) if _public(s))
            # A missing relationship needs a strong signal: an explicit import or
            # module-qualified use, not just a coincidental shared word.
            refs = _source_references(a_file["source"], _module(b_path), b_syms, module_only=True)
            if refs:
                seen_pair.add(key)
                findings.append({
                    "level": "warn",
                    "code": "edge-missing",
                    "message": (f"{a_path} <-> {b_path}: {a_path} references "
                                f"{sorted(refs)} but no edge connects their components"),
                })

    errors = sum(1 for f in findings if f["level"] == "error")
    warns = sum(1 for f in findings if f["level"] == "warn")
    summary = {
        "components": len(doc["flow"]), "edges": len(doc["edges"]),
        "cross_file_edges": cross_file, "intra_file_edges": intra_file,
        "errors": errors, "warnings": warns,
    }
    return findings, summary


def format_report(doc, findings, summary) -> str:
    out = [f"# Verify: {doc.get('title', 'workspace')}", ""]
    out.append(
        f"{summary['components']} components, {summary['edges']} edges "
        f"({summary['cross_file_edges']} cross-file checked, "
        f"{summary['intra_file_edges']} intra-file pipeline steps skipped). "
        f"{summary['errors']} errors, {summary['warnings']} warnings."
    )
    out.append("")
    unsupported = [f for f in findings if f["code"] == "edge-unsupported"]
    missing = [f for f in findings if f["code"] == "edge-missing"]
    out.append("## Edge soundness")
    if unsupported:
        for f in unsupported:
            out.append(f"- {f['level']:<5} {f['message']}")
    else:
        out.append("- every cross-file edge is supported by a reference in its source.")
    out.append("")
    out.append("## Possible missing relationships")
    if missing:
        for f in missing:
            out.append(f"- {f['level']:<5} {f['message']}")
    else:
        out.append("- no cross-file references without a corresponding edge.")
    return "\n".join(out)


def _main(argv=None):
    import json
    import sys
    from workspace_model import build_workspace

    args = argv if argv is not None else sys.argv[1:]
    strict = "--strict" in args
    as_json = "--json" in args
    positional = [a for a in args if not a.startswith("--")]
    if not positional:
        print("usage: workspace_verify.py MANIFEST.json [--strict] [--json]", file=sys.stderr)
        return 2
    doc = build_workspace(positional[0])
    findings, summary = verify_workspace(doc, strict=strict)
    if as_json:
        print(json.dumps({"summary": summary, "findings": findings}, ensure_ascii=True))
    else:
        print(format_report(doc, findings, summary))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(_main())

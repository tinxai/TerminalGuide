"""Mark the hard-to-read spots in a piece of text and show a plain version beside each."""
import argparse
import json
from pathlib import Path
import re
import sys
import tempfile

MAX_WORDS = 30  # a sentence longer than this is flagged
MAX_FLAGS = 30
SPOTS = {  # type -> (label, callout kind)
    'long-sentence': ('Long sentence', 'explanation'),
    'stacked-nouns': ('Stacked nouns', 'jargon'),
    'coined-phrase': ('Made-up phrase', 'jargon'),
    'noun-as-verb': ('Noun used as a verb', 'jargon'),
    'figurative': ('Figurative wording', 'explanation'),
    'missing-that': ("Dropped 'that'", 'explanation'),
    'other': ('Hard to read', 'explanation'),
}
BULLET = re.compile(r'\s*(?:[-*+>]|\d+[.)]|#{1,6})\s')
SENTENCE = re.compile(r'[^.!?]+(?:[.!?]+(?=\s|$)|$)')


def blocks(text):
    """(offset, text) for each run of prose, skipping code fences and splitting at bullets and blanks."""
    out, current, fenced, offset = [], None, False, 0
    for line in text.split('\n'):
        start, offset = offset, offset + len(line) + 1
        if line.lstrip().startswith('```'):
            fenced = not fenced
            current = None
            continue
        if fenced or not line.strip():
            current = None
            continue
        if current is None or BULLET.match(line):
            current = [start, line]
            out.append(current)
        else:
            current[1] += '\n' + line
    return [(start, body) for start, body in out]


def long_sentences(text, limit=MAX_WORDS):
    """Deterministic: sentences of more than `limit` words, as (quote, words)."""
    found = []
    for start, body in blocks(text):
        for match in SENTENCE.finditer(body):
            raw = match.group()
            quote = raw.strip()
            words = len(quote.split())
            if words > limit:
                found.append((quote, words))
    return found


def line_range(text, quote):
    at = text.find(quote)
    if at < 0:
        raise ValueError(f'The quote is not in the text: "{quote[:60]}"')
    first = text.count('\n', 0, at) + 1
    return first, first + quote.count('\n')


def build_annotations(text, flags, limit=MAX_WORDS):
    """Annotation entries (the cite format) from the agent's flags plus the sentence-length check."""
    if not isinstance(flags, list) or not all(isinstance(f, dict) for f in flags):
        raise ValueError('Flags must be an array of objects with quote, type and plain.')
    notes = []
    for i, flag in enumerate(flags, 1):
        kind = flag.get('type', 'other')
        if kind not in SPOTS:
            raise ValueError(f"Flag {i}: type must be one of {', '.join(SPOTS)}.")
        quote, plain = flag.get('quote'), flag.get('plain')
        if not isinstance(quote, str) or not quote.strip() or not isinstance(plain, str) or not plain.strip():
            raise ValueError(f'Flag {i}: quote and plain must be nonempty text.')
        start, end = line_range(text, quote)
        notes.append(dict(start_line=start, end_line=end, label=SPOTS[kind][0],
                          note='Plainly: ' + plain.strip(), quote=quote, kind=SPOTS[kind][1], _type=kind))
    covered = [n['quote'] for n in notes if n['_type'] == 'long-sentence']
    for quote, words in long_sentences(text, limit):
        if any(quote in c or c in quote for c in covered):
            continue
        start, end = line_range(text, quote)
        notes.append(dict(start_line=start, end_line=end, label=SPOTS['long-sentence'][0],
                          note=f'{words} words in one sentence. The reader holds the start in mind until the verb '
                               'arrives; try splitting it at "and", "which" or a semicolon.',
                          quote=quote, kind='explanation', _type='long-sentence'))
    if len(notes) > MAX_FLAGS:
        raise ValueError(f'Too many spots ({len(notes)}); keep the {MAX_FLAGS} that matter most.')
    for note in notes:
        del note['_type']
    return sorted(notes, key=lambda n: (n['start_line'], n['end_line']))


def main(argv, make_document):
    parser = argparse.ArgumentParser(prog='pg clarify', description=__doc__)
    parser.add_argument('text', help='File holding the text to clarify, or - for stdin')
    parser.add_argument('--flags', help='JSON array of {quote, type, plain} chosen by the agent')
    parser.add_argument('--max-words', type=int, default=MAX_WORDS, help='Longest sentence left unflagged')
    parser.add_argument('--title')
    parser.add_argument('--json', action='store_true', help='Print structured citation data')
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.read() if args.text == '-' else Path(args.text).read_text(encoding='utf-8')
        text = '\n'.join(raw.splitlines())
        flags = json.loads(Path(args.flags).read_text(encoding='utf-8')) if args.flags else []
        notes = build_annotations(text, flags, args.max_words)
    except (OSError, ValueError) as error:
        print(f'pg clarify: {error}', file=sys.stderr)
        return 2
    if not notes:
        print('Nothing to flag: no long sentences, and no other spots were given.')
        return 0
    with tempfile.TemporaryDirectory(prefix='pageguide-clarify-') as folder:
        source, marks = Path(folder, 'answer.md'), Path(folder, 'spots.json')
        source.write_text(text, encoding='utf-8')
        marks.write_text(json.dumps(notes), encoding='utf-8')
        doc = make_document(str(source), str(marks), args.title or 'Clarify: ' + ' '.join(text.split()[:6]))
    from herdr_integration import save_snapshot
    citations = save_snapshot(doc)
    if args.json:
        print(json.dumps(citations, ensure_ascii=True))
    else:
        print(f'{len(notes)} hard spots marked in {len(text.split())} words.')
        for citation in citations:
            print(f"[{citation['number']}] {citation['label']} (L{citation['start_line']}-{citation['end_line']})")
            print(citation['url'])
        print('Copy a URL and run `pg open`, or Ctrl-click it in Herdr.')
    return 0

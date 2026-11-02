"""Create a small Apple Numbers workbook and highlight a checked result."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

APP = Path('/Applications/Numbers.app')
USER_APP = Path.home() / 'Applications/Numbers.app'
DEFAULT_OUTPUT = Path.home() / 'Desktop/PageGuide Numbers Demo.numbers'
ROWS = [
    ('Notebook', 12, 4.5, 54),
    ('Pen Set', 20, 3, 60),
    ('Desk Lamp', 5, 18, 90),
    ('Folder', 15, 2.5, 37.5),
]
SELECTIONS = {
    'highest': dict(answer='Desk Lamp', value=90, highlighted_range='A4:D4', line=4),
    'lowest': dict(answer='Folder', value=37.5, highlighted_range='A5:D5', line=5),
}


def applescript_string(value):
    return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"') + '"'


def demo_script(output, select='highest'):
    """Return deterministic AppleScript for the toy revenue task."""
    if select not in SELECTIONS:
        raise ValueError('Selection must be highest or lowest.')
    target = applescript_string(str(Path(output).expanduser().resolve()))
    highlighted_range = SELECTIONS[select]['highlighted_range']
    return f'''set outputPath to {target}
tell application "Numbers"
  activate
  set doc to make new document
  tell doc
    tell active sheet
      set name to "Revenue Check"
      tell table 1
        set name to "Toy Sales"
        set row count to 5
        set column count to 4
        set value of cell "A1" to "Product"
        set value of cell "B1" to "Units"
        set value of cell "C1" to "Unit Price"
        set value of cell "D1" to "Revenue"
        set value of cell "A2" to "Notebook"
        set value of cell "B2" to 12
        set value of cell "C2" to 4.5
        set value of cell "D2" to 54
        set value of cell "A3" to "Pen Set"
        set value of cell "B3" to 20
        set value of cell "C3" to 3
        set value of cell "D3" to 60
        set value of cell "A4" to "Desk Lamp"
        set value of cell "B4" to 5
        set value of cell "C4" to 18
        set value of cell "D4" to 90
        set value of cell "A5" to "Folder"
        set value of cell "B5" to 15
        set value of cell "C5" to 2.5
        set value of cell "D5" to 37.5
        set background color of range "A1:D1" to {{12000, 26000, 52000}}
        set text color of range "A1:D1" to {{65535, 65535, 65535}}
        set background color of range "{highlighted_range}" to {{65535, 56000, 12000}}
        set selection range to range "{highlighted_range}"
      end tell
    end tell
    save in POSIX file outputPath
  end tell
end tell
return outputPath
'''


def numbers_app():
    for candidate in (APP, USER_APP):
        if candidate.is_dir():
            return candidate
    raise ValueError('Apple Numbers is not installed in /Applications or ~/Applications.')


def remove_managed_output(path, force=False):
    if not path.exists():
        return
    if not force:
        raise ValueError(f'Output already exists: {path}. Pass --force to replace it.')
    if path.is_symlink():
        raise ValueError('Refusing to replace a symbolic-link output.')
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()


def run_demo(output=DEFAULT_OUTPUT, force=False, select='highest'):
    if sys.platform != 'darwin':
        raise ValueError('Apple Numbers integration requires macOS.')
    numbers_app()
    if select not in SELECTIONS:
        raise ValueError('Selection must be highest or lowest.')
    if not shutil.which('osascript') or not shutil.which('open'):
        raise ValueError('macOS open and osascript commands are required.')
    output = Path(output).expanduser().resolve()
    if output.suffix.lower() != '.numbers':
        raise ValueError('Numbers output must use the .numbers extension.')
    output.parent.mkdir(parents=True, exist_ok=True)
    remove_managed_output(output, force=force)
    # Numbers does not always launch from a cold AppleScript event, so start it
    # explicitly before sending the deterministic workbook instructions.
    subprocess.run(['open', '-a', 'Numbers'], check=True, capture_output=True)
    last_error = ''
    for attempt in range(3):
        if attempt:
            time.sleep(1)
        result = subprocess.run(['osascript', '-'], input=demo_script(output, select=select), text=True,
                                capture_output=True)
        if result.returncode == 0:
            break
        last_error = (result.stderr or result.stdout).strip()
    else:
        raise ValueError('Numbers automation failed: ' + last_error)
    if not output.exists():
        raise ValueError('Numbers did not save the demo workbook.')
    selected = SELECTIONS[select]
    return dict(kind='numbers-demo', version=1, file=str(output), sheet='Revenue Check',
                table='Toy Sales', selection=select,
                task=f'Find the product with the {select} revenue.', rows=ROWS,
                answer=selected['answer'], value=selected['value'],
                highlighted_range=selected['highlighted_range'], evidence_line=selected['line'])


def evidence_document(result):
    """Build an immutable terminal snapshot of the table and checked row."""
    import hashlib
    header = 'Product\tUnits\tUnit Price\tRevenue'
    lines = [header] + ['\t'.join(str(value) for value in row) for row in result['rows']]
    source = '\n'.join(lines) + '\n'
    selected = lines[result['evidence_line'] - 1]
    note = (f"{result['answer']} has the {result['selection']} revenue: "
            f"{result['value']}. The same row is highlighted in Apple Numbers at "
            f"{result['highlighted_range']}.")
    annotation = dict(start_line=result['evidence_line'], end_line=result['evidence_line'],
                      label=f"{result['selection'].title()} revenue row", note=note,
                      quote=selected, kind='evidence')
    return dict(title='Apple Numbers revenue check', path=result['file'], source=source,
                lines=lines, annotations=[annotation], glossary=[],
                sha256=hashlib.sha256(source.encode()).hexdigest())


def save_evidence(result, screenshot=False):
    from herdr_integration import save_snapshot
    image = result.get('screenshot') if screenshot else None
    return save_snapshot(evidence_document(result), screenshot=image)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py numbers', description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    demo = sub.add_parser('demo', help='Create a toy sales workbook and highlight its top-revenue row')
    demo.add_argument('-o', '--output', default=str(DEFAULT_OUTPUT), help='Output .numbers workbook')
    demo.add_argument('--force', action='store_true', help='Replace an existing output')
    demo.add_argument('--select', choices=('highest', 'lowest'), default='highest',
                      help='Revenue row to check and highlight')
    demo.add_argument('--cite', action='store_true', help='Save terminal evidence for the checked row')
    demo.add_argument('--screenshot', action='store_true',
                      help='Capture the Numbers window and open evidence visually')
    demo.add_argument('--json', action='store_true', help='Print result metadata as JSON')
    args = parser.parse_args(argv)
    try:
        result = run_demo(args.output, force=args.force, select=args.select)
        if args.screenshot:
            from macos_screenshot import capture_front_window
            result.update(capture_front_window('Numbers'))
        citations = save_evidence(result) if args.cite or args.screenshot else []
        screenshot_citations = save_evidence(result, screenshot=True) if args.screenshot else []
        if args.json:
            print(json.dumps(dict(result, citations=citations,
                                  screenshot_citations=screenshot_citations), ensure_ascii=True))
        else:
            print('Created: ' + result['file'])
            print('Task: ' + result['task'])
            print(f"Highlighted {result['highlighted_range']}: {result['answer']} (${result['value']})")
            for citation in citations:
                print(f"Text evidence: {citation['url']}")
            for citation in screenshot_citations:
                print(f"Screenshot evidence: {citation['url']}")
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('pageguide numbers: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

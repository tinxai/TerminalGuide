"""Apple Numbers toy-workbook integration."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import numbers_evidence as numbers


class NumbersEvidenceTests(unittest.TestCase):
    def test_reproducible_shell_demo_has_all_review_sections(self):
        script = ROOT / 'examples/numbers-lowest-revenue-demo.sh'
        text = script.read_text(encoding='utf-8')
        for heading in ('USER INPUT', 'AGENT ANSWER', 'ARTIFACT', 'TEXT EVIDENCE',
                        'SCREENSHOT EVIDENCE', 'REPRODUCE'):
            self.assertIn(heading, text)
        result = subprocess.run(['sh', '-n', str(script)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_demo_script_builds_and_highlights_the_checked_row(self):
        source = numbers.demo_script('/tmp/a "quoted" workbook.numbers')
        self.assertIn('set value of cell "A4" to "Desk Lamp"', source)
        self.assertIn('set value of cell "D4" to 90', source)
        self.assertIn('set background color of range "A4:D4"', source)
        self.assertIn('set selection range to range "A4:D4"', source)
        self.assertIn('/tmp/a \\"quoted\\" workbook.numbers', source)

    def test_lowest_selection_targets_folder_and_builds_terminal_evidence(self):
        source = numbers.demo_script('/tmp/lowest.numbers', select='lowest')
        self.assertIn('set background color of range "A5:D5"', source)
        result = dict(file='/tmp/lowest.numbers', selection='lowest', rows=numbers.ROWS,
                      answer='Folder', value=37.5, highlighted_range='A5:D5', evidence_line=5)
        evidence = numbers.evidence_document(result)
        self.assertEqual(evidence['annotations'][0]['start_line'], 5)
        self.assertEqual(evidence['annotations'][0]['quote'], 'Folder\t15\t2.5\t37.5')
        self.assertIn('same row is highlighted', evidence['annotations'][0]['note'])

    def test_existing_output_requires_force_and_symlinks_are_never_replaced(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'demo.numbers'
            output.mkdir()
            with self.assertRaisesRegex(ValueError, '--force'):
                numbers.remove_managed_output(output)
            numbers.remove_managed_output(output, force=True)
            self.assertFalse(output.exists())
            target = Path(temp) / 'target'; target.mkdir()
            output.symlink_to(target)
            with self.assertRaisesRegex(ValueError, 'symbolic-link'):
                numbers.remove_managed_output(output, force=True)

    def test_run_demo_requires_a_numbers_output(self):
        with patch.object(numbers.sys, 'platform', 'darwin'), \
                patch.object(numbers, 'numbers_app', return_value=Path('/Applications/Numbers.app')), \
                patch.object(numbers.shutil, 'which', return_value='/usr/bin/tool'):
            with self.assertRaisesRegex(ValueError, '.numbers extension'):
                numbers.run_demo('/tmp/demo.csv')

    def test_run_demo_launches_numbers_saves_and_reports_the_highlight(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / 'demo.numbers'
            def run(command, **kwargs):
                if command[0] == 'osascript':
                    output.mkdir()
                return subprocess.CompletedProcess(command, 0, stdout=str(output), stderr='')
            with patch.object(numbers.sys, 'platform', 'darwin'), \
                    patch.object(numbers, 'numbers_app', return_value=Path('/Applications/Numbers.app')), \
                    patch.object(numbers.shutil, 'which', return_value='/usr/bin/tool'), \
                    patch.object(numbers.subprocess, 'run', side_effect=run) as executed:
                result = numbers.run_demo(output)
            self.assertEqual(result['highlighted_range'], 'A4:D4')
            self.assertEqual(result['answer'], 'Desk Lamp')
            self.assertEqual(executed.call_args_list[0].args[0], ['open', '-a', 'Numbers'])
            self.assertEqual(executed.call_args_list[1].args[0], ['osascript', '-'])

    @unittest.skipUnless(sys.platform == 'darwin', 'AppleScript compilation requires macOS')
    def test_generated_applescript_compiles(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'numbers.applescript'
            source.write_text(numbers.demo_script(Path(temp) / 'demo.numbers'), encoding='utf-8')
            result = subprocess.run(['osacompile', '-o', str(Path(temp) / 'numbers.scpt'), str(source)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()

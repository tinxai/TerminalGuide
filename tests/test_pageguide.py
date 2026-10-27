import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "skills/pageguide/scripts/pageguide.py"
spec = importlib.util.spec_from_file_location("pageguide", CLI)
pg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pg)


class PageGuideTests(unittest.TestCase):
    def run_cli(self, *args, **kwargs):
        return subprocess.run([sys.executable, str(CLI), *map(str, args)],
                              capture_output=True, text=True, **kwargs)

    def test_search_literal_case_and_context(self):
        text = "before\nERROR [x].*\nafter\nerror plain\n"
        hits = pg.find_matches(text, "[x].*", 1)
        self.assertEqual([h["line"] for h in hits], [2])
        self.assertEqual(hits[0]["context"], ["before", "ERROR [x].*", "after"])
        self.assertEqual(len(pg.find_matches(text, "error")), 2)
        self.assertEqual(len(pg.find_matches(text, "error", case_sensitive=True)), 1)

    def test_search_stdin_and_exit_codes(self):
        result = self.run_cli("find", "failure", "-", "--json", input="ok\nFAILURE\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)[0]["line"], 2)
        self.assertEqual(self.run_cli("find", "missing", "-", input="ok").returncode, 1)
        self.assertEqual(self.run_cli("find", "", "-", input="ok").returncode, 2)

    def test_github_fetch_cli_wires_the_mirror(self):
        import io
        from contextlib import redirect_stdout
        from unittest.mock import patch
        import github_source
        with tempfile.TemporaryDirectory() as tmp:
            blocked = self.run_cli('github', 'fetch', 'https://github.com/acme/widget',
                                   '-o', tmp, '--json')
        self.assertEqual(blocked.returncode, 2)
        self.assertIn('--explain', blocked.stderr)

        payload = dict(kind='github-source', version=1, owner='acme', repo='widget',
                       ref='main', commit='a' * 40,
                       files=[dict(path='app.py', lines=1,
                                   source_url='https://github.com/acme/widget/blob/' + 'a' * 40 + '/app.py')])
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(github_source, 'write_mirror', return_value=payload) as mirror, \
             redirect_stdout(output):
            code = pg.main(['github', 'fetch', 'https://github.com/acme/widget',
                            '--explain', '-o', tmp, '--json'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())['owner'], 'acme')
        mirror.assert_called_once()

    def test_terminal_controls_removed(self):
        raw = "\x1b[31mERROR\x1b[0m \x1b]8;;https://example.com\x07link\x1b]8;;\x07\r\nok\x00"
        self.assertEqual(pg.clean(raw), "ERROR link\nok")
        self.assertNotIn("\x1b", pg.clean("\x1b]0;malicious title\x07text"))

    def test_ranges_and_quotes_reject_false_evidence(self):
        good = dict(start_line=1, end_line=2, label="Why", note="Because", quote="first\nsecond")
        self.assertEqual(pg.validate_notes([good], ["first", "second"])[0]["end_line"], 2)
        for change in (dict(start_line=0), dict(end_line=3), dict(start_line=True),
                       dict(quote="invented"), dict(quote=""), dict(note=""), dict(kind="invalid")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                pg.validate_notes([dict(good, **change)], ["first", "second"])

    def test_original_claude_annotation_shape(self):
        note = {"start_line": 1, "label": "Read", "note": "Original format"}
        result = pg.validate_notes([note], ["hello"])
        self.assertEqual(result[0]["end_line"], 1)
        self.assertIsNone(result[0]["quote"])

    def test_glossary_whole_words_and_html_injection(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source.txt"
            attack = '</script><script>window.pwned=true</script>'
            source.write_text("rapid API\n" + attack, encoding="utf-8")
            doc = pg.make_document(str(source))
            self.assertEqual([x["term"] for x in doc["glossary"]], ["API"])
            html = pg.render_html(doc)
            self.assertNotIn(attack, html)
            embedded = html.split('<script id="pageguide-data" type="application/json">')[1].split("</script>")[0]
            self.assertIn(attack, json.loads(embedded)["source"])

    def test_view_refuses_overwrite_and_input_destruction(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, output = Path(tmp) / "a.txt", Path(tmp) / "a.html"
            source.write_text("JSON\n", encoding="utf-8")
            result = self.run_cli("view", source, "-o", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.is_file())
            self.assertEqual(self.run_cli("view", source, "-o", output).returncode, 2)
            self.assertEqual(self.run_cli("view", source, "-o", source, "--force").returncode, 2)
            self.assertEqual(source.read_text(), "JSON\n")

    def test_capture_retains_stderr_and_nonzero_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "run.log"
            result = self.run_cli("capture", "-o", output, "--", sys.executable, "-c",
                                  "import sys; print('out'); print('err',file=sys.stderr); sys.exit(7)")
            self.assertEqual(result.returncode, 7, result.stderr)
            self.assertIn("out", output.read_text())
            self.assertIn("err", output.read_text())
            before = output.read_bytes()
            self.assertEqual(self.run_cli("capture", "-o", output, "--", sys.executable, "-V").returncode, 2)
            self.assertEqual(output.read_bytes(), before)

    def test_example_guide_and_jargon(self):
        result = self.run_cli("guide", ROOT / "examples/terminal.log",
                              "--annotations", ROOT / "examples/annotations.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("[1]", result.stdout)
        self.assertIn("Backoff means", result.stdout)
        self.assertNotIn("\x1b", result.stdout)
        self.assertEqual(self.run_cli("explain", "MCP").returncode, 0)
        self.assertEqual(self.run_cli("explain", "unknown-term").returncode, 1)

    def test_installer_spaces_upgrade_and_collision(self):
        with tempfile.TemporaryDirectory(prefix="pageguide test ") as tmp:
            skill, bin_dir = Path(tmp) / "skills/pageguide", Path(tmp) / "bin"
            command = [sys.executable, str(ROOT / "install.py"), "--skill-dir", str(skill),
                       "--bin-dir", str(bin_dir)]
            for _ in range(2):
                result = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                for launcher in ("pg", "pageguide"):
                    cli = subprocess.run([sys.executable, str(bin_dir / launcher), "explain", "API"],
                                         capture_output=True, text=True)
                    self.assertEqual(cli.returncode, 0, cli.stderr)
            (skill / ".pageguide-managed").unlink()
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue((skill / "SKILL.md").exists())
            self.assertIn("name: pg", (skill / "SKILL.md").read_text(encoding="utf-8"))
            diagram_reference = skill / "references/diagram.md"
            self.assertTrue(diagram_reference.exists())
            diagram_text = diagram_reference.read_text(encoding="utf-8")
            self.assertIn('"view": "diagram"', diagram_text)
            self.assertIn('[4→5] feeds quality', diagram_text)

    def test_source_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "big.txt"
            with source.open("wb") as stream:
                stream.truncate(pg.MAX_BYTES + 1)
            with self.assertRaisesRegex(ValueError, "10 MiB"):
                pg.read_source(str(source))

    def test_installer_keeps_fast_image_runtime_on_upgrade(self):
        import importlib.util
        from unittest.mock import patch
        spec=importlib.util.spec_from_file_location('pageguide_install',ROOT/'install.py')
        installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)
        with tempfile.TemporaryDirectory(prefix='pageguide image runtime ') as tmp:
            skill,bin_dir=Path(tmp)/'skill',Path(tmp)/'bin'
            runtime=Path(tmp)/'image python'
            with patch.object(installer.subprocess,'run',return_value=subprocess.CompletedProcess([],0)):
                installer.install(skill,bin_dir,runtime)
                installer.install(skill,bin_dir)
            commands=[json.loads(line.split('=',1)[1]) for line in (skill/'herdr-plugin.toml').read_text().splitlines()
                      if line.startswith('command = [')]
            self.assertEqual(len(commands),2)
            self.assertTrue(all(command[0]==str(runtime) for command in commands))
            before=(skill/'herdr-plugin.toml').read_bytes()
            with patch.object(installer.subprocess,'run',return_value=subprocess.CompletedProcess([],1)):
                with self.assertRaisesRegex(ValueError,'Pillow'):installer.install(skill,bin_dir,runtime)
            self.assertEqual((skill/'herdr-plugin.toml').read_bytes(),before)


if __name__ == "__main__":
    unittest.main()

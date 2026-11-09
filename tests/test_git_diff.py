import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
from io import StringIO


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills/pageguide/scripts/git_diff.py"
spec = importlib.util.spec_from_file_location("git_diff", SCRIPT)
git_diff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(git_diff)


class GitDiffTests(unittest.TestCase):
    def git(self, root, *args):
        return subprocess.run(["git", "-C", str(root), *args], check=True,
                              capture_output=True, text=True)

    def test_snapshot_includes_tracked_and_untracked_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.git(root, "init", "-q")
            self.git(root, "config", "user.email", "test@example.com")
            self.git(root, "config", "user.name", "Test")
            (root / "tracked.txt").write_text("before\n")
            self.git(root, "add", "tracked.txt")
            self.git(root, "commit", "-qm", "initial")
            (root / "tracked.txt").write_text("after\n")
            (root / "new.txt").write_text("new content\n")
            snapshot = git_diff.git_snapshot(root)
            self.assertIn("tracked.txt", snapshot)
            self.assertIn("-before", snapshot)
            self.assertIn("+after", snapshot)
            self.assertIn("b/new.txt", snapshot)
            self.assertIn("+new content", snapshot)

    def test_git_add_clears_files_from_the_watched_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.git(root, "init", "-q")
            self.git(root, "config", "user.email", "test@example.com")
            self.git(root, "config", "user.name", "Test")
            (root / "tracked.txt").write_text("before\n")
            self.git(root, "add", "tracked.txt")
            self.git(root, "commit", "-qm", "initial")
            (root / "tracked.txt").write_text("after\n")
            (root / "new.txt").write_text("new\n")
            self.assertEqual(set(git_diff.diff_sections(git_diff.git_snapshot(root))),
                             {"tracked.txt", "new.txt"})
            self.git(root, "add", "tracked.txt", "new.txt")
            self.assertEqual(git_diff.git_snapshot(root), "")

    def test_numbered_diff_has_stable_source_references(self):
        self.assertEqual(git_diff.numbered("first\nsecond\n"),
                         "     1 | first\n     2 | second\n")

    def test_untracked_symlink_is_not_followed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "outside.txt"
            target.write_text("secret contents\n")
            (root / "link.txt").symlink_to(target)
            patch = git_diff._untracked_patch(root, ["link.txt"])
            self.assertIn("new symbolic link", patch)
            self.assertNotIn("secret contents", patch)

    def test_explain_attaches_snapshot_and_removes_temporary_file(self):
        seen = {}

        def fake_run(command, **kwargs):
            if command[1:4] == ["debug", "paths", "tmp"]:
                return subprocess.CompletedProcess(command, 0, tempfile.gettempdir() + "\n", "")
            if command[1:3] == ["auth", "list"]:
                return subprocess.CompletedProcess(command, 0, "OpenAI stored\n", "")
            if command[1:2] == ["models"]:
                return subprocess.CompletedProcess(command, 0,
                                                   "openai/gpt-5.3-codex-spark\n", "")
            if command[:2] == ["git", "init"]:
                return subprocess.CompletedProcess(command, 0, "", "")
            attached = Path(command[command.index("--file") + 1])
            seen["path"] = attached
            seen["content"] = attached.read_text()
            seen["agent"] = command[command.index("--agent") + 1]
            seen["model"] = command[command.index("--model") + 1]
            return subprocess.CompletedProcess(command, 0, "# Semantic diff\nUseful", "")

        git_diff._OPENCODE_TEMP.clear()
        git_diff._FALLBACK_MODEL.clear()
        with patch.object(git_diff.shutil, "which", return_value="/bin/opencode"), \
             patch.object(git_diff.subprocess, "run", side_effect=fake_run):
            answer = git_diff.explain(Path.cwd(), "+change\n", executable="opencode")
        self.assertIn("1 | +change", seen["content"])
        self.assertFalse(seen["path"].exists())
        self.assertEqual(seen["agent"], "pageguide-diff")
        self.assertEqual(seen["model"], "openai/gpt-5.3-codex-spark")
        self.assertIn("Useful", answer)

    def test_pi_codex_and_claude_run_noninteractive_isolated_requests(self):
        for agent in ("pi", "codex", "claude"):
            seen = {}
            def fake_run(command, **kwargs):
                if command[:2] == ["git", "init"]:
                    return subprocess.CompletedProcess(command, 0, "", "")
                seen["command"] = command
                seen["input"] = kwargs.get("input")
                attachment = next((item[1:] for item in command if item.startswith("@")), None)
                if attachment:
                    seen["attachment"] = Path(attachment).read_text()
                return subprocess.CompletedProcess(command, 0, "CHANGES\n- a.py: changed (L1)", "")
            with self.subTest(agent=agent), \
                    patch.object(git_diff.shutil, "which", return_value=f"/bin/{agent}"), \
                    patch.object(git_diff.subprocess, "run", side_effect=fake_run):
                answer = git_diff.explain(Path.cwd(), "+change\n", agent=agent)
            self.assertIn("CHANGES", answer)
            if agent == "pi":
                self.assertIn("--no-tools", seen["command"])
                self.assertIn("1 | +change", seen["attachment"])
            elif agent == "codex":
                self.assertIn("--ephemeral", seen["command"])
                self.assertIn("1 | +change", seen["input"])
            else:
                self.assertIn("--no-session-persistence", seen["command"])
                self.assertIn("1 | +change", seen["input"])

    def test_agent_detection_prefers_active_agent_then_installed_order(self):
        with patch.dict(git_diff.os.environ, {"PI_CODING_AGENT": "1"}, clear=True), \
                patch.object(git_diff.shutil, "which", side_effect=lambda name: f"/bin/{name}"):
            self.assertEqual(git_diff.detect_agent(), "pi")
        with patch.dict(git_diff.os.environ, {}, clear=True), \
                patch.object(git_diff.shutil, "which",
                             side_effect=lambda name: "/bin/claude" if name == "claude" else None):
            self.assertEqual(git_diff.detect_agent(), "claude")

    def test_exact_diff_cache_is_agent_model_and_content_specific(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(git_diff.os.environ, {"XDG_CACHE_HOME": tmp}):
            git_diff.save_cached_explanation("+same\n", "pi", "fast", "cached answer")
            self.assertEqual(git_diff.load_cached_explanation("+same\n", "pi", "fast"),
                             "cached answer")
            self.assertIsNone(git_diff.load_cached_explanation("+changed\n", "pi", "fast"))
            self.assertIsNone(git_diff.load_cached_explanation("+same\n", "codex", "fast"))
            self.assertIsNone(git_diff.load_cached_explanation("+same\n", "pi", "other"))

    def test_non_tty_loading_state_reports_agent_and_workload(self):
        output = StringIO()
        with patch("sys.stderr", output):
            with git_diff.loading_state("pi", 3, 2):
                pass
        self.assertIn("pi is explaining 3 changes across 2 files", output.getvalue())

    def test_diff_workload_counts_hunks_and_metadata_only_files(self):
        diff = ("diff --git a/a.py b/a.py\n@@ -1 +1 @@\n-old\n+new\n"
                "@@ -8 +8 @@\n-before\n+after\n"
                "diff --git a/renamed.py b/moved.py\nsimilarity index 100%\n")
        self.assertEqual(git_diff.diff_workload(diff), (3, 2))

    def test_watch_session_clears_old_output_once_by_default(self):
        class TtyOutput(StringIO):
            def isatty(self):
                return True

        output = TtyOutput()
        with patch("sys.stdout", output):
            git_diff.render_session_start()
        self.assertEqual(output.getvalue(), "\033[2J\033[H")

        preserved = TtyOutput()
        with patch("sys.stdout", preserved):
            git_diff.render_session_start(no_clear=True)
        self.assertEqual(preserved.getvalue(), "")

    def test_watch_shows_only_change_lists_and_no_final_summary(self):
        output = StringIO()
        first = "diff --git a/a.py b/a.py\n+first\n"
        second = first + "diff --git a/b.py b/b.py\n+second\n"
        explain = unittest.mock.Mock(return_value="CHANGES\n- a.py: changed (L1-L2)")
        with patch.object(git_diff, "repository_root", return_value=Path("/repo")), \
             patch.object(git_diff, "git_snapshot", side_effect=[first, second]), \
             patch.object(git_diff.time, "monotonic", side_effect=[0.0, 0.0, 1.0, 1.0]), \
             patch.object(git_diff.time, "sleep", side_effect=[None, KeyboardInterrupt]), \
             patch.object(git_diff, "detect_agent", return_value="pi"), \
             patch.object(git_diff, "explain", explain), \
             patch.object(git_diff, "save_evidence", return_value=[]), \
             patch("sys.stdout", output):
            status = git_diff.main(["--watch", "--debounce", "0", "--no-cache"])
        text = output.getvalue()
        self.assertEqual(status, 130)
        self.assertEqual(explain.call_count, 2)
        self.assertEqual(text.count("CHANGES"), 2)
        self.assertNotIn("detected a change", text)
        self.assertNotIn("Generating", text)
        self.assertNotIn("Final summary", text)
        self.assertNotIn("\033[2J", text)

    def test_changed_sections_identifies_files_and_files_that_became_clean(self):
        before = ("diff --git a/a.py b/a.py\n+old a\n"
                  "diff --git a/b.py b/b.py\n+old b\n")
        after = "diff --git a/a.py b/a.py\n+new a\n"
        changed = dict(git_diff.changed_sections(before, after))
        self.assertIn("+new a", changed["a.py"])
        self.assertIn("staged or reverted", changed["b.py"])

    def test_model_output_becomes_one_plain_paragraph(self):
        source = "No tools were used.\n\n# Semantic diff\n**Parser** changes `mode` at L2-L4."
        plain = git_diff.one_paragraph(source)
        self.assertEqual(plain, "Parser changes mode at L2-L4.")

    def test_change_list_layout_and_highlighted_evidence_are_preserved(self):
        citation = {"url": "https://pageguide.invalid/evidence/abc/1",
                    "reference": (2, 4), "additions": 4, "deletions": 1}
        explanation = "CHANGES\n- src/app.py: changes parsing (L2-L4)"
        rendered = git_diff.render_explanation(explanation, [citation], True)
        self.assertIn("◆ CHANGES", rendered)
        self.assertIn("──────────", rendered)
        self.assertIn("  • ", rendered)
        self.assertIn("\033[36msrc/app.py\033[0m", rendered)
        self.assertIn("\033[1;33m", rendered)
        self.assertIn(citation["url"] + "\033\\(L2-L4)", rendered)
        self.assertIn("\033[1;32m+4\033[0m", rendered)
        self.assertIn("\033[1;31m-1\033[0m", rendered)
        self.assertNotIn("Evidence:", rendered)

    def test_change_counts_ignore_diff_headers(self):
        lines = git_diff.numbered(
            "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-old\n+new\n"
        ).splitlines()
        self.assertEqual(git_diff.diff_change_counts(lines, 1, 6), (1, 1))

    def test_change_list_wraps_with_hanging_indent(self):
        explanation = ("CHANGES\n- src/long_file.py: this is a deliberately long "
                       "explanation of one focused change (L2-L4)")
        rendered = git_diff.render_explanation(explanation, [], False, width=48)
        body = [line for line in rendered.splitlines()[3:] if line]
        self.assertTrue(body[0].startswith("  • "))
        self.assertTrue(all(line.startswith("    ") for line in body[1:]))

    def test_each_annotation_gets_only_its_own_bullet_explanation(self):
        explanation = ("CHANGES\n"
                       "- a.py: changes parsing behavior (L2-L3)\n"
                       "- b.py: adds validation (L6-L8)")
        self.assertEqual(git_diff.explanation_for_range(explanation, 2, 3),
                         "a.py: changes parsing behavior (L2-L3)")
        self.assertEqual(git_diff.explanation_for_range(explanation, 6, 8),
                         "b.py: adds validation (L6-L8)")

    def test_evidence_link_uses_colored_terminal_hyperlink(self):
        url = "https://pageguide.invalid/evidence/abc/1"
        citation = {"url": url, "label": "L2-L4: src/app.py"}
        linked = git_diff.evidence_link(citation, 1, True)
        self.assertIn("\033[1;35m", linked)
        self.assertIn("\033]8;;" + url, linked)
        self.assertIn("[1 L2-L4: src/app.py]", linked)
        self.assertEqual(git_diff.evidence_link(citation, 1, False),
                         f"[1 L2-L4: src/app.py] {url}")

    def test_each_inline_reference_links_to_its_exact_evidence(self):
        first = {"url": "https://pageguide.invalid/evidence/abc/1",
                 "reference": (2, 4)}
        second = {"url": "https://pageguide.invalid/evidence/abc/2",
                  "reference": (8, 8)}
        linked = git_diff.link_evidence_references(
            "Parser changed (L2-L4), including its default (L8).", [first, second], True)
        self.assertIn(first["url"] + "\033\\(L2-L4)", linked)
        self.assertIn(second["url"] + "\033\\(L8)", linked)

    def test_missing_file_bullet_gets_deterministic_cited_fallback(self):
        diff = ("diff --git a/a.py b/a.py\n+a\n"
                "diff --git a/b.py b/b.py\n+b\n")
        completed = git_diff.complete_change_list(
            "CHANGES\n- a.py: changed (L1-L2)", diff)
        self.assertIn("- a.py: changed (L1-L2)", completed)
        self.assertIn("- b.py: changed in the current Git diff (L3-L4)", completed)

    def test_cited_ranges_are_valid_unique_and_ordered(self):
        text = "First (L7-L9), then (L2), repeated (L7-L9), invalid (L12-L10)."
        self.assertEqual(git_diff.cited_ranges(text, 20), [(7, 9), (2, 2)])

    def test_saved_annotations_match_model_citations_exactly(self):
        captured = {}

        def fake_save(doc):
            captured["doc"] = doc
            return [{"url": "https://pageguide.invalid/evidence/abc/1",
                     "label": note["label"]} for note in doc["annotations"]]

        module = types.SimpleNamespace(save_snapshot=fake_save)
        diff = "diff --git a/a.py b/a.py\n-old\n+new\n context\n"
        with patch.dict(sys.modules, {"herdr_integration": module}):
            citations = git_diff.save_evidence(Path("/repo"), diff,
                                               "Behavior changes (L2-L3).")
        note = captured["doc"]["annotations"][0]
        self.assertEqual((note["start_line"], note["end_line"]), (2, 3))
        self.assertEqual(citations[0]["reference"], (2, 3))
        self.assertEqual((citations[0]["additions"], citations[0]["deletions"]), (1, 1))
        self.assertIn("a.py", note["label"])
        self.assertEqual(note["note"], "Behavior changes (L2-L3).")

    def test_saved_multifile_diff_uses_stacked_file_card_metadata(self):
        captured = {}
        def fake_save(doc):
            captured['doc'] = doc
            return [{"url": f"https://pageguide.invalid/evidence/abc/{index}",
                     "label": note["label"]}
                    for index, note in enumerate(doc['annotations'], 1)]
        module = types.SimpleNamespace(save_snapshot=fake_save)
        diff = ("diff --git a/src/a.py b/src/a.py\n-old\n+new\n"
                "diff --git a/tests/test_a.py b/tests/test_a.py\n+test\n")
        explanation = ("CHANGES\n- src/a.py: changes behavior (L2-L3)\n"
                       "- tests/test_a.py: adds coverage (L5-L5)")
        with patch.dict(sys.modules, {"herdr_integration": module}):
            git_diff.save_evidence(Path('/repo'), diff, explanation)
        doc = captured['doc']
        self.assertEqual(doc['path'], '2 files')
        self.assertEqual([item['name'] for item in doc['files']], ['a.py', 'test_a.py'])
        self.assertEqual([item['path'] for item in doc['files']],
                         ['/repo/src/a.py', '/repo/tests/test_a.py'])
        self.assertEqual(doc['line_map'], [[0, 1], [0, 2], [0, 3],
                                           [1, 1], [1, 2]])
        self.assertEqual([item['file'] for item in doc['annotations']], [0, 1])
        self.assertFalse(doc['lines'][0].startswith('     1 |'))

    def test_each_changed_file_becomes_separate_evidence(self):
        lines = git_diff.numbered("diff --git a/a.py b/a.py\n+a\n"
                                  "diff --git a/b.py b/b.py\n+b\n").splitlines()
        self.assertEqual(git_diff.evidence_ranges(lines),
                         [(1, 2, "a.py"), (3, 4, "b.py")])

    def test_diff_header_text_inside_code_is_not_a_file_boundary(self):
        lines = git_diff.numbered("diff --git a/a.py b/a.py\n"
                                  "+needle = '| diff --git fake'\n").splitlines()
        self.assertEqual(git_diff.evidence_ranges(lines), [(1, 2, "a.py")])

    def _repo(self, root):
        self.git(root, "init", "-q")
        self.git(root, "config", "user.email", "test@example.com")
        self.git(root, "config", "user.name", "Test")

    def test_staged_snapshot_shows_only_cached_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._repo(root)
            (root / "tracked.txt").write_text("before\n")
            self.git(root, "add", "tracked.txt")
            self.git(root, "commit", "-qm", "initial")
            (root / "tracked.txt").write_text("staged\n")
            self.git(root, "add", "tracked.txt")
            # A further unstaged edit and a new untracked file must NOT appear in --staged.
            (root / "tracked.txt").write_text("staged\nunstaged\n")
            (root / "untracked.txt").write_text("loose\n")
            staged = git_diff.git_snapshot(root, staged=True)
            self.assertIn("+staged", staged)
            self.assertNotIn("+unstaged", staged)
            self.assertNotIn("untracked.txt", staged)
            unstaged = git_diff.git_snapshot(root, staged=False)
            self.assertIn("+unstaged", unstaged)
            self.assertIn("untracked.txt", unstaged)

    def test_cache_is_isolated_between_staged_and_unstaged_modes(self):
        diff = "diff --git a/a.py b/a.py\n+line\n"
        with tempfile.TemporaryDirectory() as cache:
            with patch.dict(git_diff.os.environ, {"XDG_CACHE_HOME": cache}):
                git_diff.save_cached_explanation(diff, "pi", None, "UNSTAGED EXPLANATION",
                                                 mode="unstaged")
                # Same bytes, same agent/model, but staged mode must miss.
                self.assertIsNone(
                    git_diff.load_cached_explanation(diff, "pi", None, mode="staged"))
                self.assertEqual(
                    git_diff.load_cached_explanation(diff, "pi", None, mode="unstaged"),
                    "UNSTAGED EXPLANATION")
                git_diff.save_cached_explanation(diff, "pi", None, "STAGED EXPLANATION",
                                                 mode="staged")
                self.assertEqual(
                    git_diff.load_cached_explanation(diff, "pi", None, mode="staged"),
                    "STAGED EXPLANATION")
                self.assertNotEqual(
                    git_diff.cache_key(diff, "pi", None, "staged"),
                    git_diff.cache_key(diff, "pi", None, "unstaged"))

    def test_resolve_worktree_matches_branch_directory_or_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main"
            main.mkdir()
            self._repo(main)
            (main / "f.txt").write_text("x\n")
            self.git(main, "add", "f.txt")
            self.git(main, "commit", "-qm", "initial")
            feature = Path(tmp) / "feature-wt"
            self.git(main, "worktree", "add", "-q", "-b", "feature", str(feature))
            # Match by branch short-name, by directory basename, and by full path.
            self.assertEqual(git_diff.resolve_worktree(main, "feature").resolve(),
                             feature.resolve())
            self.assertEqual(git_diff.resolve_worktree(main, "feature-wt").resolve(),
                             feature.resolve())
            self.assertEqual(git_diff.resolve_worktree(main, str(feature)).resolve(),
                             feature.resolve())

    def test_resolve_worktree_rejects_unmatched_name_with_listing(self):
        with tempfile.TemporaryDirectory() as tmp:
            main = Path(tmp) / "main"
            main.mkdir()
            self._repo(main)
            (main / "f.txt").write_text("x\n")
            self.git(main, "add", "f.txt")
            self.git(main, "commit", "-qm", "initial")
            with self.assertRaises(ValueError) as caught:
                git_diff.resolve_worktree(main, "nope")
            self.assertIn("Available worktrees", str(caught.exception))

    def test_directory_and_worktree_are_mutually_exclusive(self):
        with self.assertRaises(SystemExit):
            git_diff.main(["somedir", "--worktree", "feature", "--once"])


if __name__ == "__main__":
    unittest.main()

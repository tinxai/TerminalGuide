import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
import setup_env


class SetupEnvTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_herdr_handler_accepts_current_and_existing_citation_schemes(self):
        manifest = (ROOT / 'skills/pageguide/herdr-plugin.toml').read_text(encoding='utf-8')
        self.assertIn('https://pageguide\\.invalid/evidence|pageguide://evidence', manifest)

    def test_manifest_points_at_the_setup_python_once(self):
        manifest = self.root / 'herdr-plugin.toml'
        manifest.write_text('command = ["python3", "scripts/herdr_integration.py", "show"]\n', encoding='utf-8')
        self.assertTrue(setup_env.rewrite_manifest(manifest, '/venv/bin/python'))
        self.assertIn('command = ["/venv/bin/python", "scripts/herdr_integration.py"', manifest.read_text(encoding='utf-8'))
        self.assertFalse(setup_env.rewrite_manifest(manifest, '/venv/bin/python'))

    def test_launcher_refuses_to_replace_an_unrelated_file(self):
        other = self.root / 'pg'
        other.write_text('#!/bin/sh\necho mine\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            setup_env.write_launcher(self.root)
        self.assertEqual(other.read_text(encoding='utf-8'), '#!/bin/sh\necho mine\n')

    def test_launcher_is_created_and_can_be_refreshed(self):
        launcher = setup_env.write_launcher(self.root / 'bin')
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertIn(setup_env.SIGNATURE, launcher.read_text(encoding='utf-8'))
        self.assertEqual(setup_env.write_launcher(self.root / 'bin'), launcher)

    def test_check_changes_nothing_and_reports_missing_environment(self):
        with patch.object(setup_env, 'VENV', self.root / 'no-venv'), patch('builtins.print') as out:
            self.assertEqual(setup_env.main(['--check']), 0)
        self.assertFalse((self.root / 'no-venv').exists())
        self.assertTrue(any('not set up' in str(call) for call in out.call_args_list))

    def test_reexec_only_when_module_is_missing_and_venv_exists(self):
        with patch.object(setup_env, 'VENV', self.root / 'no-venv'), patch('os.execv') as execv:
            with patch('importlib.util.find_spec', return_value=None):
                setup_env.reexec_in_venv('pdf')
            execv.assert_not_called()
        python = self.root / 'venv/bin/python'
        python.parent.mkdir(parents=True)
        python.write_text('', encoding='utf-8')
        with patch.object(setup_env, 'VENV', self.root / 'venv'), patch('os.execv') as execv, \
                patch.dict(os.environ, {}, clear=False):
            os.environ.pop(setup_env.GUARD, None)
            with patch('importlib.util.find_spec', return_value=object()):
                setup_env.reexec_in_venv('pdf')
            execv.assert_not_called()
            with patch('importlib.util.find_spec', return_value=None):
                setup_env.reexec_in_venv('pdf')
            execv.assert_called_once()
            os.environ.pop(setup_env.GUARD, None)

    def test_pr_setup_does_not_download_browser_or_start_agent(self):
        python = self.root / 'venv/bin/python'
        python.parent.mkdir(parents=True)
        python.write_text('')
        with patch.object(setup_env, 'VENV', self.root / 'venv'), \
                patch.object(setup_env, 'has_module', return_value=True), patch.object(setup_env, 'run') as run:
            self.assertEqual(setup_env.main(['--pr']), 0)
        run.assert_called_once_with([str(python), '-m', 'pip', 'install', 'Pillow>=10', 'PyMuPDF>=1.24'])

    def test_installed_skill_routes_pr_prompts_to_packaged_workflow(self):
        skill = (ROOT / 'skills/pageguide/SKILL.md').read_text()
        workflow = (ROOT / 'skills/pageguide/references/pr.md').read_text()
        self.assertIn('references/pr.md', skill)
        self.assertIn('pg pr publish REPORT --approve', skill)
        self.assertIn('Stop here and ask the user to approve', workflow)
        for script in ('pr_evidence.py', 'pr_publish.py', 'pr_compare.py', 'pr_callout.py'):
            self.assertTrue((ROOT / 'skills/pageguide/scripts' / script).is_file())

    def test_opencode_mcp_registers_packaged_three_app_server(self):
        python = self.root / 'venv/bin/python'
        python.parent.mkdir(parents=True)
        python.write_text('', encoding='utf-8')
        server = self.root / 'skill/scripts/opencode_apps_server.py'
        server.parent.mkdir(parents=True)
        server.write_text('', encoding='utf-8')
        with patch.object(setup_env, 'VENV', self.root / 'venv'), \
                patch.object(setup_env, 'SKILL', self.root / 'skill'), \
                patch.object(setup_env.sys, 'platform', 'darwin'), \
                patch('setup_env.shutil.which', side_effect=lambda name: '/bin/' + name), \
                patch('setup_env.run') as run:
            setup_env.install_opencode_mcp()
        run.assert_any_call([str(python), '-m', 'pip', 'install', '--upgrade', 'mcp==1.30.0'])
        run.assert_any_call(['/bin/opencode', 'mcp', 'add', 'pageguide-apps', '--global', '--',
                             str(python), str(server)])

    def test_app_arrow_server_publishes_a_structured_step_contract(self):
        server = (ROOT / 'skills/pageguide/scripts/opencode_apps_server.py').read_text()
        self.assertIn('class AccessibilityTarget(BaseModel)', server)
        self.assertIn('class ScreenBoundsTarget(BaseModel)', server)
        self.assertIn("Field(discriminator='kind')", server)
        self.assertIn('class ArrowStep(BaseModel)', server)
        self.assertIn('steps: list[ArrowStep]', server)
        self.assertIn("'target': verified_target", server)
        self.assertNotIn('steps: list[dict]', server)


if __name__ == '__main__':
    unittest.main()


class WezTermHandlerTests(unittest.TestCase):
    def test_the_shipped_handler_matches_what_the_launcher_and_links_use(self):
        text = (Path(__file__).resolve().parents[1] / 'skills/pageguide/wezterm/pageguide.lua').read_text()
        self.assertIn("wezterm.on('open-uri'", text)
        self.assertIn('pageguide%.invalid/evidence/', text)
        self.assertIn('$HOME/.local/bin/pg', text)
        self.assertIn("require 'wezterm'", text)  # self-contained: does not rely on the user's config

"""Create the optional PDF/web environment for an installed skill, and link Herdr."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys

SKILL = Path(__file__).resolve().parent.parent
VENV = Path.home() / '.local/share/pageguide-pdf-venv'
PACKAGES = ['PyMuPDF>=1.24', 'Pillow>=10', 'playwright', 'python-pptx']
MCP_PACKAGES = ['mcp==1.30.0']
MODULES = {'pdf': 'pymupdf', 'web': 'playwright', 'pr': 'PIL'}
SIGNATURE = '# PageGuide managed launcher\n'
GUARD = 'PAGEGUIDE_VENV_REEXEC'


def venv_python():
    return VENV / 'bin' / 'python'


def has_module(python, name):
    try:
        return subprocess.run([str(python), '-c', 'import ' + name], capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def reexec_in_venv(feature):
    """Rerun under the setup environment when this Python lacks a feature's module."""
    name = MODULES[feature]
    python = venv_python()
    if importlib.util.find_spec(name) or os.environ.get(GUARD) or not python.is_file():
        return
    if Path(sys.executable).absolute() == python.absolute():
        return
    os.environ[GUARD] = '1'
    os.execv(str(python), [str(python)] + sys.argv)


def rewrite_manifest(manifest, python):
    """Point the Herdr plugin commands at the setup interpreter; return True if changed."""
    text = manifest.read_text(encoding='utf-8')
    new = text.replace('command = ["python3",', 'command = [' + '"' + str(python) + '",')
    if new == text:
        return False
    manifest.write_text(new, encoding='utf-8')
    return True


def write_launcher(bin_dir):
    launcher = Path(bin_dir).expanduser().absolute() / 'pg'
    if launcher.is_symlink() or (launcher.exists() and SIGNATURE not in launcher.read_text(encoding='utf-8')):
        raise ValueError(f'Refusing to replace unrelated launcher: {launcher}')
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text('#!/usr/bin/env python3\n' + SIGNATURE + 'import runpy\nrunpy.run_path('
                        + repr(str(SKILL / 'scripts' / 'pageguide.py')) + ", run_name='__main__')\n", encoding='utf-8')
    launcher.chmod(0o755)
    return launcher


def has_chromium(python):
    code = ('import os; from playwright.sync_api import sync_playwright as s\n'
            'with s() as p: raise SystemExit(0 if os.path.exists(p.chromium.executable_path) else 1)')
    try:
        return subprocess.run([str(python), '-c', code], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def status():
    python = venv_python()
    ready = python.is_file()
    return dict(venv=str(VENV), venv_exists=ready,
                pdf=ready and has_module(python, 'pymupdf') and has_module(python, 'PIL'),
                web=ready and has_module(python, 'playwright') and has_chromium(python))


def run(command):
    print('$ ' + ' '.join(command), flush=True)
    subprocess.run(command, check=True)


def install_opencode_mcp():
    """Install and globally register the packaged three-app arrow server."""
    if sys.platform != 'darwin':
        raise ValueError('The OpenCode app-arrow integration requires macOS.')
    opencode = shutil.which('opencode')
    if not opencode:
        raise ValueError('OpenCode is not installed or is not on PATH.')
    if not shutil.which('bigarrow'):
        raise ValueError('bigarrow 0.5.1 or newer is required and was not found on PATH.')
    if not venv_python().is_file():
        run([sys.executable, '-m', 'venv', str(VENV)])
    run([str(venv_python()), '-m', 'pip', 'install', '--upgrade'] + MCP_PACKAGES)
    server = SKILL / 'scripts' / 'opencode_apps_server.py'
    if not server.is_file():
        raise ValueError(f'The packaged OpenCode app server is missing: {server}')
    run([opencode, 'mcp', 'add', 'pageguide-apps', '--global', '--',
         str(venv_python()), str(server)])
    print('Configured OpenCode to start PageGuide arrows for Numbers, Weather, and Stickies.')
    print('Run /reload in an existing OpenCode session, then check /mcps.')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py setup', description=__doc__)
    parser.add_argument('--check', action='store_true', help='Only report what is installed')
    parser.add_argument('--pr', action='store_true', help='Install only PR code/PDF rendering dependencies; no browser download')
    parser.add_argument('--no-browser', action='store_true', help='Skip the Chromium download (website tasks)')
    parser.add_argument('--herdr', action='store_true', help='Register Ctrl-click evidence in Herdr')
    parser.add_argument('--launcher', action='store_true', help='Also install the pg command in ~/.local/bin')
    parser.add_argument('--opencode-mcp', action='store_true',
                        help='Configure OpenCode live arrows for Numbers, Weather, and Stickies')
    parser.add_argument('--macos-handler', action='store_true',
                        help='Build the macOS app that opens pageguide:// links in iTerm2 or Terminal')
    parser.add_argument('--remove-macos-handler', action='store_true', help='Remove that app')
    parser.add_argument('--wezterm', action='store_true',
                        help='Add the Shift-click handler to your WezTerm config (a backup is kept)')
    parser.add_argument('--remove-wezterm', action='store_true', help='Take that handler out again')
    parser.add_argument('--link-scheme', choices=('auto', 'pageguide', 'https'),
                        help='Force the citation link type; auto (default) uses https except in iTerm2 with the macOS app')
    args = parser.parse_args(argv)
    try:
        if args.pr:
            if args.check:
                ready = venv_python().is_file() and has_module(venv_python(), 'PIL')
                print('PR evidence: ' + ('ready' if ready else 'not set up'))
                return 0
            if not venv_python().is_file() or not has_module(venv_python(), 'pip'):
                if shutil.which('virtualenv'):
                    run(['virtualenv', str(VENV)])
                else:
                    run([sys.executable, '-m', 'venv', str(VENV)])
            run([str(venv_python()), '-m', 'pip', 'install', 'Pillow>=10', 'PyMuPDF>=1.24'])
            if args.launcher:
                print('Installed ' + str(write_launcher(Path.home() / '.local/bin')))
            print('PR evidence ready. Run pg pr for a local draft; pg pr publish REPORT --approve to publish.')
            return 0
        if args.opencode_mcp:
            install_opencode_mcp()
            return 0
        if args.wezterm or args.remove_wezterm:
            import wezterm_setup
            if args.remove_wezterm:
                outcome, path = wezterm_setup.remove()
                print({'removed': f'Removed the PageGuide handler from {path}.',
                       'absent': f'No PageGuide handler found in {path}.'}[outcome])
            else:
                outcome, path, saved = wezterm_setup.install()
                print({'created': f'Created {path} with the PageGuide handler.',
                       'added': f'Added the PageGuide handler to {path} (backup: {saved}).',
                       'updated': f'Updated the PageGuide handler in {path} (backup: {saved}).',
                       'present': f'The PageGuide handler is already in {path}; nothing changed.'}[outcome])
                if outcome != 'present':
                    print('WezTerm reloads it by itself. Shift-click a citation to open it.')
            return 0
        if args.macos_handler or args.remove_macos_handler or args.link_scheme:
            from macos_handler import build_app, remove_app, set_link_scheme
            if args.remove_macos_handler:
                print('Removed the macOS link handler.' if remove_app() else 'No macOS link handler found.')
            if args.macos_handler:
                python = venv_python() if venv_python().is_file() else sys.executable
                print('Built ' + str(build_app(python=python)))
            if args.link_scheme:
                set_link_scheme(args.link_scheme)
                print({'pageguide': 'New citations will always use pageguide:// links.',
                       'https': 'New citations will always use https links.',
                       'auto': 'New citations pick a link type per terminal (https, or pageguide:// in iTerm2).'}[args.link_scheme])
            return 0
        if not args.check:
            if not venv_python().is_file():
                run([sys.executable, '-m', 'venv', str(VENV)])
            run([str(venv_python()), '-m', 'pip', 'install', '--upgrade'] + PACKAGES)
            if not args.no_browser:
                run([str(venv_python()), '-m', 'playwright', 'install', 'chromium'])
            if rewrite_manifest(SKILL / 'herdr-plugin.toml', venv_python()):
                print('Herdr plugin now runs under ' + str(venv_python()))
            if args.launcher:
                print('Installed ' + str(write_launcher(Path.home() / '.local/bin')))
            if args.herdr:
                run([os.environ.get('HERDR_BIN_PATH', 'herdr'), 'plugin', 'link', str(SKILL)])
        info = status()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('Setup failed: ' + str(exc), file=sys.stderr)
        return 1
    print('PDF evidence:  ' + ('ready' if info['pdf'] else 'not set up'))
    print('Website tasks: ' + ('ready' if info['web'] else 'not set up'))
    if not (info['pdf'] and info['web']):
        print('Run: python3 ' + str(SKILL / 'scripts' / 'pageguide.py') + ' setup')
    return 0

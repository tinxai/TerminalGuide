"""Build a small macOS app that opens pageguide:// links in a new terminal window."""
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile

APP = Path.home() / 'Applications' / 'PageGuide Link Handler.app'
SCRIPT = Path(__file__).resolve().with_name('pageguide.py')
BUNDLE_ID = 'dev.pageguide.linkhandler'
LSREGISTER = ('/System/Library/Frameworks/CoreServices.framework/Frameworks/'
              'LaunchServices.framework/Support/lsregister')


def applescript_string(text):
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'


def applescript_source(python, script):
    """AppleScript that runs `pg open LINK` in iTerm2 or Terminal; ~/.config/pageguide/terminal overrides."""
    command = shlex.quote(str(python)) + ' ' + shlex.quote(str(script)) + ' open '
    return f'''on open location theURL
	set theCommand to {applescript_string(command)} & quoted form of theURL
	set choice to do shell script "cat \\"$HOME/.config/pageguide/terminal\\" 2>/dev/null || true"
	if choice is "" then
		if (do shell script "if test -d /Applications/iTerm.app || test -d \\\"$HOME/Applications/iTerm.app\\\"; then echo yes; fi") is "yes" then
			set choice to "iterm"
		else
			set choice to "terminal"
		end if
	end if
	if choice is "iterm" then
		-- Run as text so this compiles on a Mac without iTerm2 installed.
		set itermScript to "on run argv" & linefeed & "tell application \\"iTerm\\"" & linefeed & "activate" & linefeed & "create window with default profile command (item 1 of argv)" & linefeed & "end tell" & linefeed & "end run"
		run script itermScript with parameters {{theCommand}}
	else
		tell application "Terminal"
			activate
			do script theCommand
		end tell
	end if
end open location
'''


def patch_plist(info):
    """Register the pageguide:// scheme and explain the automation prompt."""
    info = dict(info)
    info['CFBundleIdentifier'] = BUNDLE_ID
    info['CFBundleName'] = 'PageGuide Link Handler'
    info['LSUIElement'] = True
    info['NSAppleEventsUsageDescription'] = 'PageGuide opens evidence links in your terminal.'
    info['CFBundleURLTypes'] = [{'CFBundleURLName': 'PageGuide evidence link',
                                 'CFBundleURLSchemes': ['pageguide']}]
    return info


def build_app(app=APP, python=None):
    if sys.platform != 'darwin':
        raise ValueError('The link handler is for macOS.')
    for tool in ('osacompile', 'codesign'):
        if not shutil.which(tool):
            raise ValueError(f'{tool} was not found.')
    app = Path(app).expanduser().absolute()
    if app.exists() and not (app / 'Contents/Resources/.pageguide-managed').is_file():
        raise ValueError(f'{app} already exists and is not managed by PageGuide.')
    app.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.pageguide-handler-') as temp:
        source = Path(temp) / 'handler.applescript'
        source.write_text(applescript_source(python or sys.executable, SCRIPT), encoding='utf-8')
        built = Path(temp) / app.name
        subprocess.run(['osacompile', '-o', str(built), str(source)], check=True, capture_output=True)
        plist = built / 'Contents/Info.plist'
        info = patch_plist(plistlib.loads(plist.read_bytes()))
        plist.write_bytes(plistlib.dumps(info))
        (built / 'Contents/Resources/.pageguide-managed').write_text('PageGuide\n', encoding='utf-8')
        subprocess.run(['codesign', '--force', '--deep', '--sign', '-', str(built)],
                       check=True, capture_output=True)
        if app.exists():
            shutil.rmtree(app)
        shutil.move(str(built), str(app))
    if os.path.exists(LSREGISTER):
        subprocess.run([LSREGISTER, '-f', str(app)], capture_output=True)
    return app


def remove_app(app=APP):
    app = Path(app).expanduser().absolute()
    if not app.exists():
        return False
    if not (app / 'Contents/Resources/.pageguide-managed').is_file():
        raise ValueError(f'{app} is not managed by PageGuide.')
    if os.path.exists(LSREGISTER):
        subprocess.run([LSREGISTER, '-u', str(app)], capture_output=True)
    shutil.rmtree(app)
    return True


def set_link_scheme(scheme):
    """pageguide or https forces that link type; auto (the default) picks one per terminal."""
    path = Path.home() / '.config/pageguide/link-scheme'
    if scheme in ('pageguide', 'https'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(scheme + '\n', encoding='utf-8')
    elif path.exists():
        path.unlink()

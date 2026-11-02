"""Safe local demos for Voice Memos, CapCut, Stickies, and QuickTime Player."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import time
import wave

from macos_screenshot import capture_front_window

CONTROL_REGIONS = {
    'voice-memos': (0.10, 0.78, 0.18, 0.20),
    'capcut': (0.14, 0.02, 0.64, 0.22),
    'stickies': (0.00, 0.00, 0.90, 0.38),
    'quicktime': (0.18, 0.12, 0.70, 0.72),
    'weather': (0.02, 0.04, 0.30, 0.38),
    'notes': (0.04, 0.04, 0.75, 0.40),
    'chess': (0.15, 0.15, 0.70, 0.70),
}

APP_CONFIG = {
    'voice-memos': dict(application='VoiceMemos', owner='Voice Memos', private=True,
                        description='Voice Memos launched; PageGuide did not record or modify any memo.'),
    'capcut': dict(application='CapCut', owner='CapCut', private=True, screen_crop=True,
                   description='CapCut launched locally; PageGuide did not import, edit, export, sign in, or publish.'),
    'stickies': dict(application='Stickies', owner='Stickies', private=False, screen_crop=True,
                     description='Created a local Stickies note containing the PageGuide demo text.'),
    'quicktime': dict(application='QuickTime Player', owner='QuickTime Player', private=False,
                      description='Generated a local one-second test tone and opened it in QuickTime Player.'),
    'quicktimeplayer': dict(application='QuickTime Player', owner='QuickTime Player', private=False,
                            description='Generated a local one-second test tone and opened it in QuickTime Player.'),
    'weather': dict(application='Weather', owner='Weather', private=False,
                    description='Opened Weather and searched for the fixed demo city San Francisco.'),
    'notes': dict(application='Notes', owner='Notes', private=False,
                  description='Created a local Notes app note containing the PageGuide demo text.'),
    'chess': dict(application='Chess', owner='Chess', private=False,
                  description='Launched Chess.app locally for a safe toy task with no game changes saved.'),
}


def state_root():
    root = Path.home() / '.local/state/pageguide/native-app-demos'
    root.mkdir(parents=True, exist_ok=True)
    return root


def run_osascript(source):
    result = subprocess.run(['osascript', '-'], input=source, text=True, capture_output=True)
    if result.returncode:
        raise ValueError((result.stderr or result.stdout).strip() or 'AppleScript failed.')
    return result.stdout.strip()


def create_sticky():
    subprocess.run(['open', '-a', 'Stickies'], check=True, capture_output=True)
    source = '''tell application "Stickies" to activate
delay 0.5
tell application "System Events"
  tell process "Stickies"
    set frontmost to true
    keystroke "n" using command down
    delay 0.5
    keystroke "PageGuide App Evidence Demo"
    key code 36
    keystroke "Local-only test note."
    key code 36
    keystroke "No data was shared."
  end tell
end tell
'''
    run_osascript(source)
    return 'Stickies note: PageGuide App Evidence Demo'


def create_test_tone(path):
    path = Path(path)
    sample_rate, duration, frequency = 8000, 1.0, 440.0
    frames = bytearray()
    for index in range(int(sample_rate * duration)):
        value = int(5000 * math.sin(2 * math.pi * frequency * index / sample_rate))
        frames.extend(struct.pack('<h', value))
    with wave.open(str(path), 'wb') as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(bytes(frames))
    return path


def open_weather():
    subprocess.run(['open', '-a', 'Weather'], check=True, capture_output=True)
    source = '''tell application "Weather" to activate
delay 1
tell application "System Events"
  tell process "Weather"
    set frontmost to true
    set p to position of front window
    click at {(item 1 of p) + 175, (item 2 of p) + 85}
    delay 0.5
    keystroke "a" using command down
    keystroke "San Francisco"
    delay 2
    key code 36
  end tell
end tell
'''
    run_osascript(source)
    time.sleep(2)
    return 'Weather location: San Francisco'


def create_note():
    subprocess.run(['open', '-a', 'Notes'], check=True, capture_output=True)
    source = '''tell application "Notes" to activate
delay 0.8
tell application "System Events"
  tell process "Notes"
    set frontmost to true
    keystroke "n" using command down
    delay 0.5
    keystroke "PageGuide App Evidence Demo"
    key code 36
    keystroke "Local-only test note."
    key code 36
    keystroke "No data was shared."
  end tell
end tell
'''
    run_osascript(source)
    return 'Notes note: PageGuide App Evidence Demo'


def open_chess():
    subprocess.run(['open', '-a', 'Chess'], check=True, capture_output=True)
    time.sleep(1)
    return 'Chess.app launched for safe toy task'


def run_demo(app, screenshot=False, allow_private_window=False):
    if sys.platform != 'darwin':
        raise ValueError('Native application demos require macOS.')
    if app == 'quicktimeplayer':
        app = 'quicktime'
    config = APP_CONFIG.get(app) or APP_CONFIG.get(app.replace('-', '_')) or APP_CONFIG[app]
    if screenshot and config.get('private') and not allow_private_window:
        raise ValueError(f"{config['owner']} may show existing private data; pass --allow-private-window only after review.")
    artifact = None
    if app == 'stickies':
        artifact = create_sticky()
    elif app == 'quicktime':
        artifact = str(create_test_tone(state_root() / 'pageguide-quicktime-test-tone.wav'))
        subprocess.run(['open', '-a', config['application'], artifact], check=True, capture_output=True)
        time.sleep(1)
    elif app == 'weather':
        artifact = open_weather()
    elif app == 'notes':
        artifact = create_note()
    elif app == 'chess':
        artifact = open_chess()
    else:
        subprocess.run(['open', '-a', config['application']], check=True, capture_output=True)
        time.sleep(1)
    result = dict(kind='native-app-demo', version=1, app=app,
                  application=config['owner'], action=config['description'],
                  artifact=artifact, captured_at=datetime.now(timezone.utc).isoformat())
    if screenshot:
        result.update(capture_front_window(config['application'], owner=config['owner'],
                                           screen_crop=config.get('screen_crop', False)))
    return result


def run_demo_trajectory(app, allow_private_window=False, progress=None,
                        guide_path='auto'):
    """Run automatically or stop with one highlighted manual action ready."""
    from mcp_step_evidence import ActionTrajectory
    if sys.platform != 'darwin':
        raise ValueError('Native application demos require macOS.')
    if app == 'quicktimeplayer':
        app = 'quicktime'
    config = APP_CONFIG[app]
    if config.get('private') and not allow_private_window:
        raise ValueError(f"{config['owner']} may show existing private data; pass --allow-private-window only after review.")
    subprocess.run(['open', '-a', config['application']], check=True, capture_output=True)
    time.sleep(1)
    def capture():
        return capture_front_window(config['application'], owner=config['owner'],
                                    screen_crop=config.get('screen_crop', False))['screenshot']
    artifact = None
    def app_state():
        return {'application': config['owner'], 'artifact': artifact}
    trajectory = ActionTrajectory(config['owner'], capture,
                                  task=config['description'], guide_path=guide_path,
                                  state_capture=app_state, progress=progress)
    trajectory.observe('mcp-connect', 'MCP tool connected',
                       f'Connect to {config["owner"]} through MCP stdio.',
                       'The application window is visible and ready for the adapter action.',
                       (0.01, 0.00, 0.70, 0.16),
                       target={'role': 'window', 'name': config['owner']})
    def perform_action():
        nonlocal artifact
        if app == 'stickies':
            artifact = create_sticky()
        elif app == 'quicktime':
            artifact = str(create_test_tone(state_root() / 'pageguide-quicktime-test-tone.wav'))
            subprocess.run(['open', '-a', config['application'], artifact], check=True, capture_output=True)
            time.sleep(1)
        elif app == 'weather':
            artifact = open_weather()
        elif app == 'notes':
            artifact = create_note()
        elif app == 'chess':
            artifact = open_chess()
        else:
            artifact = 'No risky control activated.'
        return artifact
    region = CONTROL_REGIONS.get(app, (0.05, 0.05, 0.90, 0.60))
    action_target = {'name': 'Application action target',
                     'bounds': list(region), 'source': 'checked-coordinates'}
    if guide_path == 'manual':
        trajectory.request_user_action(
            'adapter-action', 'Application action', config['description'],
            'The next control or content is highlighted; perform this action to continue.',
            region, target=action_target, parent_step='mcp-connect',
            safety='user_required',
            safety_reason='The human performs the requested application change.')
    else:
        trajectory.perform('adapter-action', 'Application action', config['description'],
                           perform_action,
                           'The target control or content is visible before the adapter acts.',
                           'The target application state is visible immediately after the adapter action.',
                           region, region, verify=lambda outcome: outcome is not None,
                           target=action_target, parent_step='mcp-connect',
                           safety='reversible',
                           safety_reason='Safe local toy action; no sharing or publishing.')
        trajectory.observe('verified-result', 'Verified application state',
                           'Inspect and verify the resulting native window.',
                           'The post-action state remains visible and no sharing or publishing occurred.',
                           (0.03, 0.12, 0.94, 0.82),
                           target={'role': 'window', 'name': config['owner']},
                           parent_step='adapter-action')
    bundle_evidence = (trajectory.bundle(f'{config["owner"]} manual walkthrough')
                       if guide_path == 'manual' else [])
    result = dict(kind='native-app-demo', version=2, app=app,
                  application=config['owner'], action=config['description'],
                  artifact=artifact, captured_at=datetime.now(timezone.utc).isoformat(),
                  guide_path=guide_path,
                  status='awaiting_user' if guide_path == 'manual' else 'completed',
                  task_completed=guide_path != 'manual',
                  screenshot=capture(), steps=trajectory.steps,
                  trajectory=trajectory.manifest(), bundle_evidence=bundle_evidence,
                  evidence_views={'completion': trajectory.evidence('completion'),
                                  'guide': trajectory.evidence('guide', 'auto'),
                                  'guide_manual': trajectory.evidence('guide', 'manual'),
                                  'guide_auto': trajectory.evidence('guide', 'auto')})
    return result


def evidence_document(result):
    lines = [
        f"Application\t{result['application']}",
        f"Action\t{result['action']}",
        f"Artifact\t{result['artifact'] or 'No user content created'}",
        f"Captured\t{result['captured_at']}",
    ]
    source = '\n'.join(lines) + '\n'
    annotation = dict(start_line=1, end_line=4, label=f"{result['application']} demo",
                      note=result['action'], quote=lines[0], kind='evidence')
    return dict(title=f"{result['application']} app evidence", path='-', source=source,
                lines=lines, annotations=[annotation], glossary=[],
                sha256=hashlib.sha256(source.encode()).hexdigest())


def save_evidence(result, screenshot=False):
    from herdr_integration import save_snapshot
    image = result.get('screenshot') if screenshot else None
    return save_snapshot(evidence_document(result), screenshot=image)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py apps', description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    demo = sub.add_parser('demo', help='Run a safe local native-application demo')
    demo.add_argument('app', choices=tuple(APP_CONFIG))
    demo.add_argument('--cite', action='store_true', help='Save normal text evidence')
    demo.add_argument('--screenshot', action='store_true', help='Also save native-window evidence')
    demo.add_argument('--allow-private-window', action='store_true',
                      help='Allow capture of Voice Memos or CapCut windows that may show existing data')
    demo.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        result = run_demo(args.app, args.screenshot, args.allow_private_window)
        citations = save_evidence(result) if args.cite or args.screenshot else []
        screenshot_citations = save_evidence(result, screenshot=True) if args.screenshot else []
        payload = dict(result, citations=citations, screenshot_citations=screenshot_citations)
        if args.json:
            print(json.dumps(payload, ensure_ascii=True))
        else:
            print(result['action'])
            for citation in citations:
                print('Text evidence: ' + citation['url'])
            for citation in screenshot_citations:
                print('Screenshot evidence: ' + citation['url'])
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('pageguide apps: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

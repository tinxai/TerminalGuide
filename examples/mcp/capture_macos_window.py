#!/usr/bin/env python3
"""Open a macOS MCP application and capture its front window as PNG."""
import argparse
import json
from pathlib import Path
import platform
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'skills/pageguide/scripts'))
from macos_screenshot import capture_front_window, require_capture_access


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true',
                        help='Only verify macOS screen-capture access')
    parser.add_argument('--app', help='Path or name of the MCP application')
    parser.add_argument('--owner', help='CoreGraphics owner name; defaults to the app name')
    parser.add_argument('--output')
    parser.add_argument('--wait', type=float, default=1)
    args = parser.parse_args(argv)
    try:
        if platform.system() != 'Darwin':
            raise RuntimeError('Native MCP application screenshots require macOS.')
        require_capture_access()
        if args.check:
            print(json.dumps({'screen_capture': 'available'}))
            return 0
        if not args.app or not args.output:
            parser.error('--app and --output are required unless --check is used')
        app = str(Path(args.app).expanduser().resolve()) if args.app.endswith('.app') else args.app
        application_name = Path(app).stem if app.endswith('.app') else app
        result = capture_front_window(app, args.output, args.wait,
                                      owner=args.owner or application_name)
        result['owner'] = args.owner or application_name
        print(json.dumps(result, indent=2))
        return 0
    except Exception as exc:
        print('capture_macos_window: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

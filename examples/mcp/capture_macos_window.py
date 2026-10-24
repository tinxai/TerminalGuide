#!/usr/bin/env python3
"""Open a macOS app and capture its largest visible window as PNG."""
import argparse
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time


def quartz():
    try:
        import Quartz
        return Quartz
    except ImportError as exc:
        raise RuntimeError("PyObjC Quartz is required for native window discovery.") from exc


def require_capture_access():
    q = quartz()
    if not q.CGPreflightScreenCaptureAccess():
        raise RuntimeError(
            "macOS Screen Recording permission is required. Enable the terminal or Herdr "
            "under System Settings > Privacy & Security > Screen & System Audio Recording, "
            "then restart it before rerunning the test.")


def windows(owner):
    q = quartz()
    options = q.kCGWindowListOptionOnScreenOnly | q.kCGWindowListExcludeDesktopElements
    found = []
    for item in q.CGWindowListCopyWindowInfo(options, q.kCGNullWindowID):
        bounds = item.get("kCGWindowBounds", {})
        if (item.get("kCGWindowOwnerName") == owner and item.get("kCGWindowLayer") == 0
                and bounds.get("Width", 0) >= 400 and bounds.get("Height", 0) >= 300):
            found.append(item)
    return sorted(found, key=lambda item: item["kCGWindowBounds"]["Width"] * item["kCGWindowBounds"]["Height"], reverse=True)


def capture(app, owner, output, wait):
    require_capture_access()
    app_path = Path(app).expanduser().resolve()
    if not app_path.is_dir() or app_path.suffix != ".app":
        raise RuntimeError(f"Progress Tracker app bundle was not found: {app_path}")
    subprocess.run(["open", "-a", str(app_path)], check=True)
    q = quartz()
    display = q.CGDisplayBounds(q.CGMainDisplayID())
    deadline = time.monotonic() + wait
    window = None
    previous_bounds = None
    stable_samples = 0
    while time.monotonic() < deadline:
        matches = []
        for candidate in windows(owner):
            bounds = candidate["kCGWindowBounds"]
            intersects = (float(bounds["X"]) < float(display.origin.x + display.size.width)
                          and float(bounds["X"] + bounds["Width"]) > float(display.origin.x)
                          and float(bounds["Y"]) < float(display.origin.y + display.size.height)
                          and float(bounds["Y"] + bounds["Height"]) > float(display.origin.y))
            if intersects:
                matches.append(candidate)
        if matches:
            candidate = matches[0]
            bounds_key = tuple(round(float(candidate["kCGWindowBounds"][key]))
                               for key in ("X", "Y", "Width", "Height"))
            stable_samples = stable_samples + 1 if bounds_key == previous_bounds else 0
            previous_bounds = bounds_key
            if stable_samples >= 1:
                window = candidate
                break
        time.sleep(0.08)
    if window is None:
        raise RuntimeError(f"No stable {owner} window appeared on the main display.")
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    # Window-only capture can return opaque black pixels for SwiftUI windows on
    # recent macOS. Capture the main display and crop exact window bounds instead.
    with tempfile.TemporaryDirectory() as temp:
        full_path = Path(temp) / "display.png"
        result = subprocess.run(["screencapture", "-x", "-D", "1", str(full_path)],
                                capture_output=True, text=True)
        if result.returncode or not full_path.is_file():
            raise RuntimeError(result.stderr.strip() or "macOS could not capture the display.")
        root = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(root / "skills/pageguide/scripts"))
        from png_viewport import PNGViewport
        full = full_path.read_bytes()
        viewport = PNGViewport(full)
        scale_x = viewport.width / float(display.size.width)
        scale_y = viewport.height / float(display.size.height)
        bounds = window["kCGWindowBounds"]
        x = round((float(bounds["X"]) - float(display.origin.x)) * scale_x)
        y = round((float(bounds["Y"]) - float(display.origin.y)) * scale_y)
        width = round(float(bounds["Width"]) * scale_x)
        height = round(float(bounds["Height"]) * scale_y)
        output.write_bytes(viewport.crop(x, y, width, height))
    data = output.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise RuntimeError("Captured application window is not a PNG.")
    captured = PNGViewport(data)
    captured.decode()
    color_channels = min(3, captured.channels)
    if not any(captured.pixels[index + channel]
               for index in range(0, len(captured.pixels), captured.channels)
               for channel in range(color_channels)):
        output.unlink(missing_ok=True)
        raise RuntimeError(
            "macOS returned an opaque black capture. Restart the terminal or Herdr "
            "after granting Screen Recording permission, then rerun the test.")
    bounds = window["kCGWindowBounds"]
    clean_bounds = {key: float(bounds[key]) for key in ("X", "Y", "Width", "Height")}
    return dict(owner=owner, window_id=int(window["kCGWindowNumber"]),
                bounds=clean_bounds, screenshot=str(output))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Only verify macOS screen-capture access")
    parser.add_argument("--app", help="Path to the Progress Tracker .app bundle")
    parser.add_argument("--owner", default="Progress Tracker")
    parser.add_argument("--output")
    parser.add_argument("--wait", type=float, default=10)
    args = parser.parse_args(argv)
    try:
        if platform.system() != "Darwin":
            raise RuntimeError("Native Progress Tracker screenshot capture requires macOS.")
        require_capture_access()
        if args.check:
            print(json.dumps({"screen_capture": "available"}))
            return 0
        if not args.app or not args.output:
            parser.error("--app and --output are required unless --check is used")
        print(json.dumps(capture(args.app, args.owner, args.output, args.wait), indent=2))
        return 0
    except Exception as exc:
        print("capture_macos_window: " + str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

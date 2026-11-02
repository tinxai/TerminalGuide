"""Talk to your coding agent: record your voice, turn it into text on this machine, and hand it over.

`pg voice` records from the microphone until you press Enter, transcribes with a local
Whisper model (nothing is uploaded), prints the text and copies it to the clipboard so you
can paste it as your next message. `--file AUDIO` transcribes a recording you already have.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

DEFAULT_MODEL = 'base.en'
SAMPLE_RATE = 16000
PACKAGE = 'faster-whisper'
MAX_SECONDS = 600


class VoiceError(ValueError):
    pass


def venv_python():
    from setup_env import venv_python as find
    return find()


def python_with_whisper():
    """The interpreter that has faster-whisper: this one, else the PageGuide environment."""
    candidates = [Path(sys.executable)]
    venv = venv_python()
    if venv.is_file():
        candidates.append(venv)
    for python in candidates:
        probe = subprocess.run([str(python), '-c', 'import faster_whisper'], capture_output=True)
        if probe.returncode == 0:
            return python
    return None


def install():
    """Add the speech-to-text package to the PageGuide environment (about 150 MB with the model)."""
    venv = venv_python()
    if not venv.is_file():
        raise VoiceError('Run `pg setup` first; it creates the PageGuide environment.')
    subprocess.run([str(venv), '-m', 'pip', 'install', '--upgrade', PACKAGE], check=True)
    return venv


def record_command(path, device='default', ffmpeg=None):
    ffmpeg = ffmpeg or shutil.which('ffmpeg')
    if not ffmpeg:
        raise VoiceError('Recording needs ffmpeg (brew install ffmpeg), or pass --file with a recording.')
    if sys.platform != 'darwin':
        raise VoiceError('Recording from the microphone is only set up on macOS; pass --file with a recording.')
    return [ffmpeg, '-hide_banner', '-loglevel', 'error', '-f', 'avfoundation', '-i', ':' + str(device),
            '-ac', '1', '-ar', str(SAMPLE_RATE), '-y', str(path)]


def record(path, seconds=None, device='default', wait=None):
    """Record until Enter (or `seconds`). `wait` is a hook so tests need no keyboard."""
    process = subprocess.Popen(record_command(path, device), stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        if wait:
            wait()
        elif seconds:
            try:
                process.wait(timeout=seconds)
            except subprocess.TimeoutExpired:
                pass
        else:
            print('Listening… speak, then press Enter to stop.', file=sys.stderr)
            input()
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        if process.poll() is None:
            try:
                process.stdin.write(b'q')
                process.stdin.flush()
            except OSError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
    error = process.stderr.read().decode('utf-8', 'replace').strip() if process.stderr else ''
    if not Path(path).is_file() or Path(path).stat().st_size < 1000:
        hint = ' Allow your terminal to use the microphone in System Settings > Privacy & Security.' if sys.platform == 'darwin' else ''
        raise VoiceError('Nothing was recorded.' + hint + (' ffmpeg said: ' + error.splitlines()[-1] if error else ''))
    return path


WORKER = r'''
import json, subprocess, sys
import numpy
from faster_whisper import WhisperModel
path, model, language, ffmpeg = sys.argv[1:5]
# Decode with ffmpeg ourselves: faster-whisper's own loader breaks on some PyAV versions.
raw = subprocess.run([ffmpeg, "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1", "-ar", "16000", "-"],
                     capture_output=True, check=True).stdout
audio = numpy.frombuffer(raw, dtype=numpy.float32)
engine = WhisperModel(model, device="cpu", compute_type="int8")
segments, info = engine.transcribe(audio, language=(language or None), vad_filter=True)
print(json.dumps({"text": " ".join(s.text.strip() for s in segments).strip(), "language": info.language}))
'''


def transcribe(path, model=DEFAULT_MODEL, language='en'):
    """Local Whisper through faster-whisper; the model is downloaded once and cached."""
    python = python_with_whisper()
    if not python:
        raise VoiceError('No speech-to-text engine yet. Run `pg voice --install` once.')
    if model.endswith('.en') and language not in ('', 'en'):
        raise VoiceError(f'{model} only understands English; pick another --model for {language}.')
    # -I keeps the scripts folder off the import path so none of our modules shadows a library
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        raise VoiceError('Transcription needs ffmpeg to read the recording (brew install ffmpeg).')
    result = subprocess.run([str(python), '-I', '-c', WORKER, str(path), model, language or '', ffmpeg],
                            capture_output=True, text=True)
    if result.returncode != 0:
        tail = (result.stderr.strip().splitlines() or ['unknown error'])[-1]
        raise VoiceError('Transcription failed: ' + tail)
    try:
        return json.loads(result.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise VoiceError('Transcription returned nothing readable.')


def clean(text):
    return ' '.join(str(text).split())


def copy_to_clipboard(text):
    tool = shutil.which('pbcopy') or shutil.which('wl-copy') or shutil.which('xclip')
    if not tool:
        return False
    command = [tool, '-selection', 'clipboard'] if tool.endswith('xclip') else [tool]
    return subprocess.run(command, input=text.encode('utf-8')).returncode == 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py voice', description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--file', help='Transcribe this recording instead of using the microphone')
    parser.add_argument('--seconds', type=float, help='Stop recording after this long instead of waiting for Enter')
    parser.add_argument('--device', default='default', help='Microphone: default or an index from `ffmpeg -f avfoundation -list_devices true -i ""`')
    parser.add_argument('--model', default=DEFAULT_MODEL,
                        help=f'Whisper model: tiny.en, base.en (default), small.en, or a multilingual one such as small')
    parser.add_argument('--language', default='en', help='Spoken language code, or empty to detect')
    parser.add_argument('--no-copy', action='store_true', help='Do not copy the text to the clipboard')
    parser.add_argument('--keep', metavar='DIR', help='Keep the recording in this directory')
    parser.add_argument('--install', action='store_true', help='Install the speech-to-text engine once, then exit')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        if args.install:
            print('Installed in ' + str(install()))
            return 0
        if args.seconds is not None and not 0 < args.seconds <= MAX_SECONDS:
            raise VoiceError(f'--seconds must be between 0 and {MAX_SECONDS}.')
        if not python_with_whisper():
            raise VoiceError('No speech-to-text engine yet. Run `pg voice --install` once (it downloads a small model on first use).')
        with tempfile.TemporaryDirectory(prefix='pageguide-voice-') as temp:
            if args.file:
                audio = Path(args.file).expanduser()
                if not audio.is_file():
                    raise VoiceError(f'{audio} was not found.')
            else:
                audio = record(Path(temp) / 'voice.wav', args.seconds, args.device)
            result = transcribe(audio, args.model, args.language)
            if args.keep and not args.file:
                keep = Path(args.keep).expanduser()
                keep.mkdir(parents=True, exist_ok=True)
                shutil.copy2(audio, keep / 'voice.wav')
        text = clean(result.get('text', ''))
        if not text:
            raise VoiceError('No speech was heard. Move closer to the microphone and try again.')
        copied = False if args.no_copy else copy_to_clipboard(text)
        if args.json:
            print(json.dumps({'text': text, 'language': result.get('language'), 'copied': copied}))
        else:
            print(text)
            print('(copied to the clipboard; paste it as your message)' if copied else '', file=sys.stderr)
        return 0
    except (OSError, VoiceError, subprocess.CalledProcessError) as exc:
        print(f'pageguide: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())

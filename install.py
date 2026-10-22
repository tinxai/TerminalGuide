#!/usr/bin/env python3
"""Install the self-contained PageGuide skill and CLI without pip or sudo."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

SOURCE = Path(__file__).resolve().parent / "skills" / "pageguide"
MARKER = ".pageguide-managed"
AGENT_MARKER = "# PageGuide managed OpenCode agent"


def install(skill_dir, bin_dir):
    skill_dir, bin_dir = Path(skill_dir).expanduser().absolute(), Path(bin_dir).expanduser().absolute()
    if skill_dir == SOURCE or SOURCE in skill_dir.parents or skill_dir in SOURCE.parents:
        raise ValueError("Install outside the source tree.")
    if skill_dir.is_symlink():
        raise ValueError(f"Refusing to replace symlink: {skill_dir}")
    if skill_dir.exists() and not (skill_dir / MARKER).is_file():
        raise ValueError(f"{skill_dir} already exists and is not managed by this installer.")
    launchers = [bin_dir / "pg", bin_dir / "pageguide"]
    signature = "# PageGuide managed launcher\n"
    for launcher in launchers:
        if launcher.is_symlink() or (launcher.exists() and signature not in launcher.read_text(encoding="utf-8")):
            raise ValueError(f"Refusing to replace unrelated launcher: {launcher}")
    skill_dir.parent.mkdir(parents=True, exist_ok=True)
    bin_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".pageguide-install-", dir=skill_dir.parent) as temp:
        stage = Path(temp) / "skill"
        shutil.copytree(SOURCE, stage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        (stage / MARKER).write_text("PageGuide 0.2.0\n", encoding="utf-8")
        backup = Path(temp) / "previous"
        if skill_dir.exists():
            skill_dir.rename(backup)
        try:
            stage.rename(skill_dir)
            content = "#!/usr/bin/env python3\n" + signature + "import runpy\nrunpy.run_path(" + repr(str(skill_dir / "scripts" / "pageguide.py")) + ", run_name='__main__')\n"
            for launcher in launchers:
                fd, name = tempfile.mkstemp(prefix=".pageguide-", dir=bin_dir)
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as stream:
                        stream.write(content)
                    os.chmod(name, 0o755)
                    os.replace(name, launcher)
                finally:
                    if os.path.exists(name):
                        os.unlink(name)
        except Exception:
            shutil.rmtree(skill_dir, ignore_errors=True)
            if backup.exists():
                backup.rename(skill_dir)
            raise
    return skill_dir, launchers[0]


def install_opencode_agent(agent_dir):
    agent_dir = Path(agent_dir).expanduser().absolute()
    target = agent_dir / "pageguide-diff.md"
    if target.exists() and AGENT_MARKER not in target.read_text(encoding="utf-8"):
        raise ValueError(f"Refusing to replace unrelated OpenCode agent: {target}")
    source = SOURCE / "opencode-agents" / "pageguide-diff.md"
    agent_dir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".pageguide-agent-", dir=agent_dir)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(source.read_text(encoding="utf-8"))
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-dir", default=str(Path.home() / ".agents/skills/pageguide"))
    parser.add_argument("--bin-dir", default=str(Path.home() / ".local/bin"))
    parser.add_argument("--agent-dir", default=str(Path.home() / ".config/opencode/agents"))
    parser.add_argument("--herdr", action="store_true", help="Also register Ctrl-click evidence overlays in Herdr")
    args = parser.parse_args()
    try:
        skill, launcher = install(args.skill_dir, args.bin_dir)
        agent = install_opencode_agent(args.agent_dir)
    except (OSError, ValueError) as exc:
        print(f"Install failed: {exc}", file=sys.stderr)
        return 1
    print(f"Installed skill: {skill}\nInstalled CLI: {launcher}\nInstalled OpenCode agent: {agent}")
    print('In Codex, use $pg or select it through /skills. Restart Codex if needed.')
    print(f"Ensure {launcher.parent} is on PATH. No shell startup files were changed.")
    if args.herdr:
        try:
            result = subprocess.run([os.environ.get("HERDR_BIN_PATH", "herdr"), "plugin", "link", str(skill)])
        except OSError as exc:
            print(f"Skill installed, but Herdr registration failed: {exc}", file=sys.stderr)
            return 1
        if result.returncode:
            print("Skill installed, but Herdr registration failed. Check herdr plugin link output.", file=sys.stderr)
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())

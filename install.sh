#!/bin/sh
# Downloadable bootstrap. Requires Python 3.9+ and git; private repos also need
# authenticated gh or git credentials. Run from a reviewed checkout when possible.
set -eu
command -v python3 >/dev/null 2>&1 || { echo "Python 3.9+ is required." >&2; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else "Python 3.9+ is required.")'
pageguide_script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ -f "$pageguide_script_dir/install.py" ] && [ -f "$pageguide_script_dir/skills/pageguide/SKILL.md" ]; then
    exec python3 "$pageguide_script_dir/install.py" "$@"
fi
pageguide_temp=$(mktemp -d)
trap 'rm -rf "$pageguide_temp"' EXIT HUP INT TERM
if command -v gh >/dev/null 2>&1; then
    gh repo clone tinxai/pageguide_terminal "$pageguide_temp/repo" -- --depth 1
else
    git clone --depth 1 https://github.com/tinxai/pageguide_terminal.git "$pageguide_temp/repo"
fi
python3 "$pageguide_temp/repo/install.py" "$@"

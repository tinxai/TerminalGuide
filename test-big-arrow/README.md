# Big-arrow fresh-install tests

These scripts provision the feature and nothing else. They freshly install a
copied PageGuide skill snapshot, install `bigarrow` through Homebrew when needed,
install the Python MCP dependency, register the local `pageguide-apps` server,
verify permissions and connectivity, and open a clean agent workspace outside
this repository.

Test unmerged changes from this checkout:

```sh
./test-big-arrow/test-opencode.sh --local
./test-big-arrow/test-claude-code.sh --local
```

To freshly install and print only the three readiness checks without launching
an agent:

```sh
./test-big-arrow/test-opencode.sh --local --check-only
./test-big-arrow/test-claude-code.sh --local --check-only
```

The report confirms: (1) `pageguide-apps` MCP is connected, (2) `bigarrow` is
installed with required macOS permissions, and (3) the selected `pg` skill
snapshot was freshly installed.

After the app-arrow changes are merged, omit `--local` to test the current
GitHub `main` commit:

```sh
./test-big-arrow/test-opencode.sh
./test-big-arrow/test-claude-code.sh
```

Each script preflights its selected source before asking to replace an existing
global `pg` installation. It does not generate or inject a test prompt. After the
agent opens, ask a normal app-guide question; the installed `pg` skill owns the
feature instructions and behavior.

# Big-arrow fresh-install tests

These scripts install a copied PageGuide skill snapshot, configure the local
`pageguide-apps` MCP server, verify `bigarrow`, and open a clean test workspace
outside this repository.

Test unmerged changes from this checkout:

```sh
./test-big-arrow/test-opencode.sh --local
./test-big-arrow/test-claude-code.sh --local
```

After the app-arrow changes are merged, omit `--local` to test the current
GitHub `main` commit:

```sh
./test-big-arrow/test-opencode.sh
./test-big-arrow/test-claude-code.sh
```

Each script preflights its selected source before asking to replace an existing
global `pg` installation. The generated `TESTING.md` contains the Weather Search
prompt for the interactive arrow test.

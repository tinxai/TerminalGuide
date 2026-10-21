# PageGuide troubleshooting

## Evidence link incident: link visible, overlay did not open

### Symptoms

The PageGuide skill and CLI installed successfully, and an answer displayed a
citation such as:

```text
https://pageguide.invalid/evidence/0123456789abcdef0123456789abcdef/1
```

However, Ctrl-clicking it did not initially open the Herdr evidence overlay.
Opening the URL in a browser also failed.

### What happened

Several separate issues appeared during setup and diagnosis:

1. **The skill directory was executed as a command.**
   `~/.agents/skills/pageguide` is a directory, not an executable. The shell
   therefore reported `permission denied`. The executable is
   `~/.local/bin/pageguide`.
2. **The Herdr plugin was not registered.**
   `herdr plugin list` initially reported `No plugins installed`. Installing an
   Agent Skill does not by itself register its optional Herdr link handler.
3. **The first setup wrapper used an incompatible link invocation.**
   `herdr plugin link --enabled PATH` produced `unknown option: PATH` with Herdr
   0.9.3. `plugin link` already enables a local plugin by default, so the fixed
   setup uses `herdr plugin link PATH` without `--enabled`.
4. **The modified click reached the plugin but failed its focus check.**
   `herdr plugin log list --plugin pageguide.evidence` showed:

   ```text
   pageguide: Focus the citation pane first; Herdr overlays open over the active pane.
   ```

   The action used `focused_pane_id`, which could refer to the pane focused
   before Herdr processed the modified click. The handler now prefers the fresh
   `HERDR_PANE_ID` supplied to the link action—the pane that originated the
   click—and still verifies that pane before opening an overlay.
5. **The Herdr client had updated while the running server had not.**
   `herdr status` showed client 0.9.5 and server 0.9.3. Compatible versions can
   remain connected, but restarting is required to run the new server binary.
6. **`CITATION_URL` was interpreted literally.**
   It is a placeholder in documentation, not a valid citation. It must be
   replaced with the complete generated `https://pageguide.invalid/...` URL.

After the pane-context fix, Herdr plugin logs recorded successful
`plugin_pane_opened` results.

## Recommended installation

From a reviewed checkout:

```sh
./setup.sh
```

The setup script now:

- installs the shared Codex/Pi skill and a Claude Code skill copy;
- installs the `pageguide` launcher;
- adds the default launcher directory to the shell startup file;
- checks Python and the minimum Herdr version;
- links the plugin without the incompatible `--enabled` flag;
- verifies that `pageguide.evidence` is present and enabled;
- ensures an explicitly disabled `ui.mouse_capture` setting is enabled;
- detects a client/server Herdr version mismatch without killing active panes;
- renders the example annotations; and
- creates, loads, validates, and removes a temporary evidence snapshot.

The final click cannot be automated safely by setup because it depends on the
user's live terminal pane and pointer event.

## Diagnostic sequence

### 1. Verify installations

```sh
pageguide --version
herdr --version
herdr plugin list --plugin pageguide.evidence --json
herdr status
```

The plugin should be enabled. If `herdr status` reports different client and
server versions, restart when it is safe to do so:

```sh
herdr server stop
herdr
```

This affects a live terminal workspace, so setup intentionally does not do it
automatically.

### 2. Generate a known-good citation

```sh
pageguide cite examples/terminal.log \
  --annotations examples/annotations.json
```

This command writes a local snapshot and prints one URL per annotation. The
`.invalid` hostname is intentional: it is a local routing marker and must not be
opened as a public website.

### 3. Validate evidence without Herdr UI

Replace the placeholder with an actual URL, retaining the quotes:

```sh
python3 skills/pageguide/scripts/herdr_integration.py \
  show 'https://pageguide.invalid/evidence/ID/1' --plain
```

If this succeeds, snapshot lookup, JSON parsing, source hashing, annotation
ranges, and quote validation are working.

Common errors:

- `Not a PageGuide evidence citation`: a placeholder, truncated URL, query, or
  fragment was supplied.
- `Evidence snapshot is missing`: the URL came from another machine/user, the
  state directory differs, or the snapshot was deleted.
- `Snapshot hash does not match`: the snapshot file was altered.

### 4. Activate the link correctly

Inside Herdr:

1. Make the citation's pane visible.
2. Hold **Control**, including on macOS—not Command.
3. Click the full visible URL if the agent renders the Markdown label and URL
   separately.

Herdr link handlers require `ui.mouse_capture = true`, which is the default.

### 5. Inspect click handling

```sh
herdr plugin log list --plugin pageguide.evidence
```

Interpretation:

- **No new log:** Herdr did not receive a matching Ctrl-click. Check mouse
  capture, click the raw URL, and ensure the click occurs inside Herdr.
- **`Focus the citation pane first`:** update/reinstall this checkout with
  `./setup.sh`; old copies used stale focus context.
- **`status: succeeded` and `plugin_pane_opened`:** the handler opened an
  overlay. Look for the focused `PageGuide Evidence` overlay and press `q` or
  Escape to close it.
- **Missing snapshot or invalid citation:** return to steps 2 and 3.

### 6. Test overlay opening directly

From the intended, focused Herdr pane:

```sh
python3 skills/pageguide/scripts/herdr_integration.py open \
  'https://pageguide.invalid/evidence/ID/1' \
  --target-pane "$HERDR_PANE_ID"
```

Use this only as a diagnostic. A normal Ctrl-click supplies the pane context.
The helper refuses to switch focus or open over an unrelated pane.

## HTML fallback

Herdr is optional. A portable offline report can be generated with:

```sh
pageguide view examples/terminal.log \
  --annotations examples/annotations.json \
  -o /tmp/pageguide-demo.html --open
```

The HTML report embeds the source snapshot and annotations. Sharing the report
also shares that embedded content.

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

   Pi can retain an obsolete inherited pane ID after Herdr recreates its pane.
   The handler now prefers live click metadata and, for an authenticated link
   event, resolves Herdr's current focused pane only when it belongs to the same
   tab and workspace. It does not focus or select an unrelated pane.
5. **The Herdr client had updated while the running server had not.**
   `herdr status` showed client 0.9.5 and server 0.9.3. Compatible versions can
   remain connected, but restarting is required to run the new server binary.
6. **Pi fullscreen mode intercepted the click before Herdr saw it.**
   In this case the plugin log showed no new entry at all. Complete setup now
   configures Pi with `"tuiMode": "regular"` and nested terminal settings
   (`"terminal": {"hyperlinks": true}`), preserving all unrelated settings.
   Fully restart Pi after setup. Use
   `./setup.sh --no-pi-config` if you prefer fullscreen mode and its
   terminal-specific modified-click behavior.
7. **`CITATION_URL` was interpreted literally.**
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
- configures Pi regular TUI mode and OSC 8 hyperlinks for reliable Ctrl-clicks;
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
Pi must run in regular TUI mode for a plain Ctrl-click to reach Herdr; rerun
`./setup.sh` and fully restart Pi if its plugin log gets no new entry.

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

## Overlay scrolling inside tmux

### Symptom

In the terminal evidence overlay, the mouse wheel scrolls inconsistently under
tmux: **wheel-up works but plain wheel-down does not**, or neither plain
direction works, while **Ctrl + wheel (Ctrl + scroll up/down) works reliably**.

### Why plain scroll does not work

The overlay is an ncurses application. To receive wheel events it turns on
terminal mouse reporting. Under tmux on macOS, the wheel is delivered in the
legacy X10 mouse encoding, and Apple's bundled ncurses decodes it unreliably:

- **Wheel-up** decodes to `BUTTON4_PRESSED` (`0x00080000`) and works.
- **Plain wheel-down** arrives as `BUTTON5_PRESSED` **or'd with**
  `REPORT_MOUSE_POSITION` (observed `0x0a000000`), or as a malformed state such
  as `0x1001`, or it makes `getmouse()` return `ERR`. The decoder cannot tell
  these apart from motion/position reports, so the scroll is dropped.
- **Ctrl + wheel** carries a modifier bit that nudges the event onto a clean
  decode path, so it is reported correctly in both directions.

The overlay also requests SGR mouse mode (`1006`), which encodes every wheel
event unambiguously and is parsed directly by the overlay (ncurses does not
parse it under this terminfo). When the terminal and tmux honor SGR, plain
scroll works; when they do not, the request is silently ignored and plain
wheel-down still fails. This is a terminal/tmux/terminfo limitation, not a bug
in the decode logic, which is verified against the captured encodings in
`tests/test_herdr.py`.

### Workaround (current)

Use any of these, which are reliable in every terminal:

- **Ctrl + scroll up / down** — the supported mouse gesture for now.
- **Keyboard:** `↑`/`↓` or `j`/`k` (line), `Space`/`PageDown` and `PageUp`
  (page), `Shift+↑`/`Shift+↓` (fast).
- The on-screen **`[ UP ]` / `[ DOWN ]`** buttons in the footer (click).

Pasting into the overlay is wrapped in bracketed-paste markers and ignored, so a
paste can no longer be interpreted as commands (which previously opened search
and exited).

## HTML fallback

Herdr is optional. A portable offline report can be generated with:

```sh
pageguide view examples/terminal.log \
  --annotations examples/annotations.json \
  -o /tmp/pageguide-demo.html --open
```

The HTML report embeds the source snapshot and annotations. Sharing the report
also shares that embedded content.

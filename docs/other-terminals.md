# Using PageGuide outside Herdr

Ctrl-click to open evidence is a Herdr feature. Everything else works in any terminal,
including tmux, WezTerm, iTerm2 and plain Terminal. Evidence links look like
`https://pageguide.invalid/evidence/<id>/<n>`. They are IDs for evidence saved on your
machine, not web addresses, so a browser can't open them.

## Open a link yourself

Copy the link from the agent's answer, then run:

```sh
pg open                  # reads the link from your clipboard
pg open 'https://pageguide.invalid/evidence/<id>/<n>'
pg open --plain LINK     # print the evidence as text
```

`pg open` shows the same pane Herdr shows, in the current terminal. `q` or Esc closes it.
On macOS it reads the clipboard with `pbpaste`; on Linux it needs `wl-paste` or `xclip`.
`pg` is the launcher from `pageguide.py setup --launcher`; otherwise run
`python3 SKILL_DIR/scripts/pageguide.py open ...`.

## tmux

Open the pane in a popup over your work:

```sh
pg open --popup          # inside tmux; uses the clipboard link
```

A key binding makes it one keystroke. Add this to `~/.tmux.conf`, copy a link, and press
`prefix` then `O`:

```tmux
bind-key O run-shell "pg open --popup"
```

If images look wrong inside tmux, turn on passthrough with `set -g allow-passthrough on`
and use a terminal that supports the Kitty graphics protocol.

## WezTerm

By default WezTerm opens a clicked link in your browser, which shows "site can't be
reached" for evidence links. Add this to `~/.wezterm.lua`, before `return config`, so a
click opens the pane in a new tab instead (`q` closes it):

```lua
wezterm.on('open-uri', function(window, pane, uri)
  if not uri:find('^https://pageguide%.invalid/evidence/') then
    return
  end
  -- One click can raise this event more than once; open a single tab.
  local last = wezterm.GLOBAL.pageguide_last or {}
  local now = os.time()
  if last.uri == uri and now - last.time < 3 then
    return false
  end
  wezterm.GLOBAL.pageguide_last = { uri = uri, time = now }
  window:perform_action(
    act.SpawnCommandInNewTab {
      args = { '/bin/zsh', '-lc', 'exec "$HOME/.local/bin/pg" open "$1"', 'pg', uri },
    },
    pane
  )
  return false
end)
```

This assumes `local act = wezterm.action` is defined, as in WezTerm's examples, and that
`pg` is at `~/.local/bin/pg` (create it with `pageguide.py setup --launcher`). The login
shell gives it your usual `PATH`, because a WezTerm started from the Dock has a short one.
Other links still open in the browser. WezTerm reloads the file by itself.

**Hold Shift when you click.** Agents like Claude Code capture the mouse, so a plain click
goes to the agent, which opens the link in your browser itself and WezTerm never sees it.
Shift-click makes WezTerm handle the link, which runs the handler above.

Inside tmux with `mouse on`, tmux captures the mouse the same way. Shift-click works there
too, or copy the link and run `pg open`.

## iTerm2 and other macOS terminals

iTerm2 has no setting that runs a command when you click a link, so Cmd-click sends an
`https://pageguide.invalid/...` link to your browser ("site can't be reached"). On macOS you
can instead give citations their own link type that opens a small helper app:

```sh
python3 SKILL_DIR/scripts/pageguide.py setup --macos-handler
```

This builds `~/Applications/PageGuide Link Handler.app`, registers it for `pageguide://`
links. In iTerm2 only (and only with the app installed), new citations use that link type;
Herdr, WezTerm and other terminals keep `https` links. Clicking one opens a new iTerm2 window
(or Terminal if iTerm2 isn't installed) running `pg open` for that citation. `q` closes it.
The first time, macOS asks whether the app may control iTerm2; allow it. To use another
terminal, put `terminal` (or `iterm`) in `~/.config/pageguide/terminal`.

Force a link type with `setup --link-scheme https|pageguide` and return to the per-terminal
default with `--link-scheme auto`. Remove the app with `setup --remove-macos-handler`.

Whether your terminal turns a `pageguide://` link into something clickable depends on the
terminal and agent. Pasting one into a shell and running `open 'pageguide://evidence/...'`
always works.

## What was checked

- The viewer runs and closes with `q` in a plain tmux session outside Herdr.
- `pg open --popup` starts a tmux popup running the viewer.
- In WezTerm 20240203, a Shift-click on a link opens the pane in a new tab. A plain click opened the browser, because Claude Code captures the mouse.
- The macOS app opens a new iTerm2 window running the viewer when `open pageguide://evidence/...` runs. Cmd-clicking such a link in iTerm2 opened the viewer (confirmed by the user).
- Not checked: images through tmux, the tmux key binding, and Linux clipboard tools.

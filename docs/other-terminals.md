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

By default WezTerm opens a clicked link in your browser, which shows "page can't be
opened" for evidence links. Add this to `~/.wezterm.lua`, before `return config`, so a
click opens the pane in a new tab instead (`q` closes it):

```lua
wezterm.on('open-uri', function(window, pane, uri)
  if uri:find('^https://pageguide%.invalid/evidence/') then
    window:perform_action(
      act.SpawnCommandInNewTab {
        args = { '/bin/zsh', '-lc', 'exec "$HOME/.local/bin/pg" open "$1"', 'pg', uri },
      },
      pane
    )
    return false
  end
end)
```

This assumes `local act = wezterm.action` is defined, as in WezTerm's examples, and that
`pg` is at `~/.local/bin/pg` (create it with `pageguide.py setup --launcher`). The login
shell gives it your usual `PATH`, because a WezTerm started from the Dock has a short one.
Other links still open in the browser.

Inside tmux, tmux receives mouse clicks when `mouse on` is set. Hold Shift while clicking
to let WezTerm handle the link, or copy the link and run `pg open`.

## What was checked

- The viewer runs and closes with `q` in a plain tmux session outside Herdr.
- `pg open --popup` starts a tmux popup running the viewer.
- The WezTerm config above loads without errors in WezTerm 20240203. Not checked: a real click, images through tmux, the tmux key binding, and Linux clipboard tools.

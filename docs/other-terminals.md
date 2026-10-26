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

WezTerm can run a command when you click a link, so a click could open the pane. This is
a sketch, not tested: a hyperlink rule that matches the evidence link, plus an `open-uri`
handler that starts `pg open LINK` in a new pane or window. See WezTerm's documentation for
`hyperlink_rules` and the `open-uri` event, and check that it still sees the link when
tmux runs inside WezTerm.

## What was checked

- The viewer runs and closes with `q` in a plain tmux session outside Herdr.
- `pg open --popup` starts a tmux popup running the viewer.
- Not checked: images through tmux, the key binding, WezTerm, and Linux clipboard tools.

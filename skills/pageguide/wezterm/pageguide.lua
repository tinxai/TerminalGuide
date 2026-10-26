-- PageGuide for WezTerm: Shift-click a citation to open its evidence in a new tab.
--
-- Copy everything in this file into ~/.wezterm.lua, above the line `return config`.
-- It needs `pg` at ~/.local/bin/pg (create it with: pg setup --launcher).
-- WezTerm reloads its config by itself. Other links still open in your browser.
do
  local wezterm = require 'wezterm'
  local act = wezterm.action

  -- Use a dedicated Shift-click binding instead of WezTerm's default
  -- CompleteSelectionOrOpenLink action, which can select text when an agent or
  -- multiplexer has enabled mouse reporting. Captured links should use OSC 8;
  -- the bundled smoke test emits that form explicitly.
  config.mouse_bindings = config.mouse_bindings or {}
  table.insert(config.mouse_bindings, {
    event = { Down = { streak = 1, button = 'Left' } },
    mods = 'SHIFT',
    action = act.Nop,
  })
  table.insert(config.mouse_bindings, {
    event = { Up = { streak = 1, button = 'Left' } },
    mods = 'SHIFT',
    action = act.OpenLinkAtMouseCursor,
  })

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
end

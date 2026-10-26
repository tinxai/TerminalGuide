-- PageGuide for WezTerm: Shift-click a citation to open its evidence in a new tab.
--
-- Copy everything in this file into ~/.wezterm.lua, above the line `return config`.
-- It needs `pg` at ~/.local/bin/pg (create it with: pg setup --launcher).
-- WezTerm reloads its config by itself. Other links still open in your browser.
do
  local wezterm = require 'wezterm'
  local act = wezterm.action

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

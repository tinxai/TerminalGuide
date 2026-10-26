"""Shared evidence colors, syntax colors and source-region overlays."""


# One stable palette identifies global evidence citations everywhere: source
# overlays, annotation cards, classic diagrams, and the truecolor staged map.
EVIDENCE_RGB = ((0xb6, 0x9a, 0xff), (0x76, 0xba, 0xff), (0x70, 0xe4, 0xa0),
                (0xf3, 0xd8, 0x70), (0xf4, 0x9b, 0xcf), (0xff, 0xb8, 0x6b))


def evidence_slot(number):
    """Zero-based palette slot for a one-based global citation number."""
    return (number - 1) % len(EVIDENCE_RGB)


def evidence_rgb(number):
    """Truecolor used for the same global citation number everywhere."""
    return EVIDENCE_RGB[evidence_slot(number)]


def init_code_palette(curses):
    colors, panels, syntax, tint = {}, {}, {}, {}
    if curses.has_colors():
        try:
            curses.start_color()
            curses.use_default_colors()
            # Match the web viewer's evidence palette. Use true 24-bit color
            # where the terminal allows it, fall back to the nearest xterm
            # 256-color indices, then to the eight base colors.
            web = EVIDENCE_RGB
            palette = None
            if getattr(curses, 'COLORS', 0) >= 256 and curses.can_change_color():
                try:
                    for slot, (r, g, b) in enumerate(web, 16):
                        curses.init_color(slot, r * 1000 // 255, g * 1000 // 255, b * 1000 // 255)
                    palette = tuple(range(16, 22))
                except curses.error:
                    palette = None
            if palette is None:
                palette = ((141, 75, 114, 222, 218, 215) if getattr(curses, 'COLORS', 0) >= 256
                           else (curses.COLOR_MAGENTA, curses.COLOR_CYAN, curses.COLOR_GREEN,
                                 curses.COLOR_YELLOW, curses.COLOR_BLUE, curses.COLOR_RED))
            for pair, color in enumerate(palette, 1):
                curses.init_pair(pair, color, -1)
                colors[pair] = curses.color_pair(pair)
            # Dark 256-color backgrounds keep white callout text readable.
            # Basic terminals receive the closest dark built-in colors.
            dark_backgrounds = ((54, 24, 22, 58, 17, 52) if getattr(curses, 'COLORS', 0) >= 256
                                else (curses.COLOR_MAGENTA, curses.COLOR_BLUE,
                                      curses.COLOR_GREEN, curses.COLOR_RED) * 2)
            for offset, background in enumerate(dark_backgrounds[:6], 7):
                curses.init_pair(offset, curses.COLOR_WHITE, background)
                panels[offset - 6] = curses.color_pair(offset)
            # Editor syntax palette so the source keeps its own colors while
            # the evidence color is reserved for the region bracket.
            syn_rgb = {'keyword': (0xc7, 0x92, 0xea), 'string': (0xec, 0xc4, 0x8d),
                       'comment': (0x7f, 0x84, 0x8e), 'number': (0xd1, 0x9a, 0x66)}
            syn_256 = {'keyword': 176, 'string': 180, 'comment': 243, 'number': 173}
            syn_basic = {'keyword': curses.COLOR_MAGENTA, 'string': curses.COLOR_YELLOW,
                         'comment': curses.COLOR_BLUE, 'number': curses.COLOR_GREEN}
            truecolor = getattr(curses, 'COLORS', 0) >= 256 and curses.can_change_color()
            syn_fg = {'default': -1}
            for syn_pair, key in enumerate(('keyword', 'string', 'comment', 'number'), 20):
                try:
                    if truecolor:
                        slot = syn_pair + 20
                        r, g, b = syn_rgb[key]
                        curses.init_color(slot, r * 1000 // 255, g * 1000 // 255, b * 1000 // 255)
                        fg = slot
                    elif getattr(curses, 'COLORS', 0) >= 256:
                        fg = syn_256[key]
                    else:
                        fg = syn_basic[key]
                    curses.init_pair(syn_pair, fg, -1)
                    syntax[key] = curses.color_pair(syn_pair)
                    syn_fg[key] = fg
                except curses.error:
                    pass
            # Tinted region blocks: the same syntax colours on a *very*
            # subtle tint of each evidence colour (~9% over the dark base),
            # so a region reads as a faint card without the fill competing
            # with the code. Falls back to the dark 256-colour blocks.
            if getattr(curses, 'COLORS', 0) >= 256:
                base = (0x11, 0x15, 0x1c)
                tint_bg = []
                for region in range(6):
                    slot = 50 + region
                    if truecolor:
                        try:
                            r, g, b = (base[i] + (web[region][i] - base[i]) * 9 // 100 for i in range(3))
                            curses.init_color(slot, r * 1000 // 255, g * 1000 // 255, b * 1000 // 255)
                            tint_bg.append(slot)
                        except curses.error:
                            tint_bg.append(dark_backgrounds[region])
                    else:
                        tint_bg.append(dark_backgrounds[region])
                pair_num = 56
                for region in range(6):
                    for kind in ('default', 'keyword', 'string', 'comment', 'number'):
                        try:
                            curses.init_pair(pair_num, syn_fg.get(kind, curses.COLOR_WHITE), tint_bg[region])
                            tint[(region, kind)] = curses.color_pair(pair_num)
                        except curses.error:
                            pass
                        pair_num += 1
        except curses.error:
            pass
    return colors, panels, syntax, tint

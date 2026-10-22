"""Terminal capability fallbacks for the shared code overlay palette."""
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'))
from code_style import init_code_palette


class CodeStyleTests(unittest.TestCase):
    def terminal(self,colors=256,has_colors=True,reject_tints=False):
        pairs = {}
        def init_pair(pair,fg,bg):
            if reject_tints and pair>=56:
                raise RuntimeError('Unsupported pair')
            pairs[pair] = (fg,bg)
        terminal = SimpleNamespace(
            COLORS=colors,COLOR_WHITE=7,COLOR_MAGENTA=5,COLOR_CYAN=6,
            COLOR_GREEN=2,COLOR_YELLOW=3,COLOR_BLUE=4,COLOR_RED=1,
            error=RuntimeError,has_colors=lambda:has_colors,
            start_color=lambda:None,use_default_colors=lambda:None,
            can_change_color=lambda:False,init_pair=init_pair,
            color_pair=lambda pair:pair<<8)
        return terminal,pairs

    def test_overlay_preserves_syntax_foregrounds_on_each_region_background(self):
        terminal,pairs = self.terminal()
        colors,_,syntax,tints = init_code_palette(terminal)
        self.assertEqual(len(colors),6)
        backgrounds=[]
        for region in range(6):
            default=pairs[tints[(region,'default')]>>8]
            backgrounds.append(default[1])
            self.assertNotEqual(default[1],-1)
            for kind in ('keyword','string','comment','number'):
                fg,bg=pairs[tints[(region,kind)]>>8]
                self.assertEqual(fg,pairs[syntax[kind]>>8][0])
                self.assertEqual(bg,default[1])
        self.assertEqual(len(set(backgrounds)),6)

    def test_basic_and_monochrome_terminals_keep_readable_source(self):
        terminal,_=self.terminal(colors=8)
        colors,_,syntax,tints=init_code_palette(terminal)
        self.assertEqual(len(colors),6)
        self.assertEqual(len(syntax),4)
        self.assertFalse(tints)
        terminal,pairs=self.terminal(has_colors=False)
        self.assertEqual(init_code_palette(terminal),({},{},{},{}))
        self.assertFalse(pairs)

    def test_unsupported_overlay_pairs_keep_normal_syntax_colors(self):
        terminal,_=self.terminal(reject_tints=True)
        colors,_,syntax,tints=init_code_palette(terminal)
        self.assertEqual(len(colors),6)
        self.assertEqual(len(syntax),4)
        self.assertFalse(tints)

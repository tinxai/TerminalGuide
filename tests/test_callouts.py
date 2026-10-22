import sys
from pathlib import Path
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'))
from web_callout import layout_callout, svg_callout


class CalloutTests(unittest.TestCase):
    def test_label_does_not_cover_target_and_tip_points_to_it(self):
        for box in [dict(x=400,y=400,width=160,height=40),dict(x=0,y=0,width=100,height=30),dict(x=850,y=650,width=120,height=45),dict(x=1,y=250,width=50,height=100)]:
            with self.subTest(box=box):
                layout=layout_callout(box,dict(width=1000,height=700),'This is the target')
                target,label=layout['target'],layout['label_box']
                self.assertTrue(label['x']+label['width'] <= target['x'] or target['x']+target['width'] <= label['x'] or label['y']+label['height'] <= target['y'] or target['y']+target['height'] <= label['y'])
                self.assertGreaterEqual(label['x'],0); self.assertGreaterEqual(label['y'],0)
                self.assertLessEqual(label['x']+label['width'],1000)
                self.assertLessEqual(label['y']+label['height'],700)
                tx,ty=layout['tip'];dx,dy=layout['direction']
                if dx: self.assertAlmostEqual(ty,target['y']+target['height']/2)
                if dy: self.assertAlmostEqual(tx,target['x']+target['width']/2)

    def test_labels_are_text_not_svg_or_script(self):
        layout=layout_callout(dict(x=400,y=400,width=160,height=40),dict(width=1000,height=700),'<script>alert(1)</script> & evidence')
        svg=svg_callout(layout)
        root=ElementTree.fromstring(svg)
        self.assertNotIn('<script>',svg)
        self.assertNotIn('script',[element.tag.rsplit('}',1)[-1] for element in root.iter()])
        self.assertIn('<script>alert(1)</script>', ''.join(root.itertext()))

    def test_offscreen_or_no_space_is_reported(self):
        for box in [dict(x=1100,y=100,width=20,height=40),dict(x=0,y=0,width=1000,height=700)]:
            with self.assertRaises(ValueError): layout_callout(box,dict(width=1000,height=700),'Evidence')


if __name__=='__main__': unittest.main()

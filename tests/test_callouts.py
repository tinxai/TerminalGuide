import sys
from pathlib import Path
import unittest
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills/pageguide/scripts'))
from web_callout import layout_callout, svg_callout, normalize_style, COLORS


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

    def test_color_rotation_explicit_colors_and_readable_contrast(self):
        self.assertNotEqual(normalize_style(index=0)['color'],normalize_style(index=1)['color'])
        for name,color in COLORS.items():
            self.assertEqual(normalize_style({'color':name})['color'],color)
        self.assertEqual(normalize_style({'color':'#123abc'})['color'],'#123abc')
        self.assertEqual(normalize_style({'color':'white'})['contrast'],'#111111')
        self.assertEqual(normalize_style({'color':'yellow'})['contrast'],'#111111')
        self.assertEqual(normalize_style({'color':'black'})['contrast'],'#ffffff')

    def test_shapes_target_styles_and_sizes_keep_svg_text_safe(self):
        box=dict(x=400,y=400,width=160,height=40)
        viewport=dict(width=1000,height=700)
        dimensions=[]
        for size in ('S','M','L'):
            layout=layout_callout(box,viewport,'Inspect this result',{'color':'red','size':size})
            dimensions.append(layout['label_box']['height'])
        self.assertLess(dimensions[0],dimensions[1]);self.assertLess(dimensions[1],dimensions[2])
        for shape in ('bend','straight','zigzag'):
            for style in ('arrow','ring','box'):
                layout=layout_callout(box,viewport,'Target <not markup>',
                                      {'color':'green','shape':shape,'style':style,'corners':'sharp'})
                root=ElementTree.fromstring(svg_callout(layout))
                tags=[n.tag.rsplit('}',1)[-1] for n in root.iter()]
                self.assertEqual('polygon' in tags,style=='arrow')
                self.assertEqual('ellipse' in tags,style=='ring')
                self.assertIn('Target <not markup>', ''.join(root.itertext()))
                paths=[n.attrib['d'] for n in root.iter() if n.tag.endswith('path')]
                self.assertTrue(all((' C ' in p)==(shape=='bend') for p in paths))

    def test_invalid_styles_are_rejected_instead_of_interpreted_as_svg(self):
        for options in ({'color':'url(javascript:alert(1))'},{'shape':'<script>'},
                        {'size':'XL'},{'style':'solid'},{'corners':'unknown'},
                        {'onload':'alert(1)'},'red'):
            with self.subTest(options=options),self.assertRaises(ValueError):
                normalize_style(options)


if __name__=='__main__': unittest.main()

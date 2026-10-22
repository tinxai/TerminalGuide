"""Verify exported Scratch programs, including SB3's inlined numeric shadows."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'examples/webmcp'))
from scratch_code_adapter import verify_saved_program


class ScratchProjectTests(unittest.TestCase):
    def project(self):
        return {'targets':[{'isStage':False,'name':'Sprite1','blocks':{
            'pageguide-demo-flag':{'opcode':'event_whenflagclicked','next':'pageguide-demo-move'},
            'pageguide-demo-move':{'opcode':'motion_movesteps','parent':'pageguide-demo-flag',
                                   'inputs':{'STEPS':[1,[4,'50']]}}}}]}

    def test_verifies_inline_and_referenced_numeric_shadows(self):
        document=self.project()
        self.assertEqual(verify_saved_program(document,'Sprite1')['name'],'Sprite1')
        blocks=document['targets'][0]['blocks']
        blocks['pageguide-demo-move']['inputs']['STEPS']=[1,'number']
        blocks['number']={'fields':{'NUM':['50',None]}}
        self.assertEqual(verify_saved_program(document,'Sprite1')['name'],'Sprite1')

    def test_rejects_wrong_values_and_disconnected_commands(self):
        original=self.project()
        for change in ('value','parent','next','opcode'):
            document=copy.deepcopy(original);blocks=document['targets'][0]['blocks']
            if change=='value':blocks['pageguide-demo-move']['inputs']['STEPS']=[1,[4,'5']]
            elif change=='parent':blocks['pageguide-demo-move']['parent']=None
            elif change=='next':blocks['pageguide-demo-flag']['next']=None
            else:blocks['pageguide-demo-move']['opcode']='looks_say'
            with self.subTest(change=change),self.assertRaises(RuntimeError):
                verify_saved_program(document,'Sprite1')

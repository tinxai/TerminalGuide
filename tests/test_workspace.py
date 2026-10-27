"""Multi-file evidence integrity and actual navigation across source anchors."""
import copy
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

SCRIPTS = Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'
sys.path.insert(0,str(SCRIPTS))
import workspace_model as model
import workspace_evidence as ui
import herdr_integration as integration
from code_diagram import diagram, hit_node, move_node
from code_diagram_v2 import render as render_v2
from diagram_viewer_v2 import (focus_position as v2_focus_position,
                               hit_target as hit_v2_target,
                               parent_focus as parent_v2_focus)

ANSI_RE = re.compile(r'\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]')


def plain(text):
    return ANSI_RE.sub('', text)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = patch.dict(os.environ,XDG_STATE_HOME=str(self.root/'state'))
        self.env.start();self.addCleanup(self.env.stop)
        (self.root/'pkg').mkdir()
        (self.root/'app.py').write_text('from pkg.worker import run\n\nrun()\n')
        (self.root/'pkg/worker.py').write_text('def run():\n    return "done"\n')
        (self.root/'context.txt').write_text('Context only\n')
        self.plan = dict(version=1,title='Request flow',root='.',files=[
            dict(path='app.py',annotations=[dict(id='start',start_line=3,end_line=3,label='Call runner',note='Hand off to the worker.',quote='run()')]),
            dict(path='pkg/worker.py',annotations=[dict(id='work',start_line=1,end_line=2,label='Do the work',note='Return the saved result.',quote='return "done"')]),
            dict(path='context.txt',annotations=[])],flow=[
                dict(id='entry',label='Start request',file='app.py',annotation='start'),
                dict(id='worker',label='Run worker',file='pkg/worker.py',annotation='work')],
            edges=[{'from':'entry','to':'worker','label':'calls'}])
        self.manifest = self.root/'workspace.json'
        self.write_plan()

    def write_plan(self):
        self.manifest.write_text(json.dumps(self.plan))

    def document(self):
        return model.build_workspace(self.manifest)

    def saved(self):
        citations = integration.save_snapshot(self.document())
        doc,index = integration.load_snapshot(citations[0]['url'])
        return doc,citations

    def run_screen(self,keys,state=None):
        import curses
        doc = state.doc if state is not None else self.saved()[0]
        state = state or ui.WorkspaceState(doc,0)
        screen = MagicMock()
        screen.getmaxyx.return_value = (30,140)
        screen.getch.side_effect = keys
        with patch.object(curses,'curs_set'),patch.object(curses,'mousemask'),patch.object(curses,'has_colors',return_value=False),patch.object(ui.os,'write'):
            ui.run_workspace(screen,doc,state)
        return state,screen

    def test_snapshot_keeps_all_files_when_originals_change_or_disappear(self):
        doc,citations = self.saved()
        (self.root/'app.py').write_text('changed')
        (self.root/'pkg/worker.py').unlink()
        self.manifest.unlink()
        loaded,index = integration.load_snapshot(citations[1]['url'])
        self.assertEqual(index,1)
        self.assertEqual(loaded['version'],3)
        self.assertIn('return "done"',loaded['files'][1]['source'])
        self.assertEqual(citations[1]['file'],'pkg/worker.py')
        self.assertEqual([a['file_index'] for a in loaded['annotations']],[0,1])
        self.assertIn('pkg/worker.py : L1-2',integration.plain_excerpt(loaded,index))
        self.assertIn('[2] Do the work',integration.plain_excerpt(loaded,index))
        snapshot = next((self.root/'state/pageguide/evidence').glob('*.json'))
        self.assertEqual(snapshot.stat().st_mode&0o777,0o600)

    def test_rejects_invalid_quotes_duplicate_ids_and_missing_graph_anchors(self):
        variants = []
        bad = copy.deepcopy(self.plan);bad['files'][0]['annotations'][0]['quote']='missing';variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['files'][0]['annotations'][0].pop('quote');variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['files'].append(bad['files'][0]);variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['files'][0]['annotations']*=2;variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['flow'][0]['annotation']='absent';variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['flow'].append(bad['flow'][0]);variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['edges'][0]['to']='absent';variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['edges'][0]['to']=[];variants.append(bad)
        bad = copy.deepcopy(self.plan);bad['edges'][0]['style']='dotted';variants.append(bad)
        for value in variants:
            self.manifest.write_text(json.dumps(value))
            with self.subTest(plan=value),self.assertRaises(ValueError):self.document()

    def test_paths_and_symlinks_cannot_escape_selected_root(self):
        for path in ('../outside.py','/etc/passwd','pkg/../app.py','./app.py','pkg\\worker.py'):
            self.plan['files'][0]['path']=path;self.write_plan()
            with self.subTest(path=path),self.assertRaises(ValueError):self.document()
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside)/'outside.py';target.write_text('run()')
            (self.root/'escape.py').symlink_to(target)
            self.plan['files'][0]['path']='escape.py';self.write_plan()
            with self.assertRaisesRegex(ValueError,'escapes'):self.document()

    def test_tampered_embedded_source_is_rejected(self):
        _,citations = self.saved()
        path = next((self.root/'state/pageguide/evidence').glob('*.json'))
        value = json.loads(path.read_text());value['files'][1]['source']='changed'
        path.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError,'hash mismatch'):integration.load_snapshot(citations[0]['url'])

    def test_limits_and_invalid_citation_numbers(self):
        with patch.object(model,'MAX_FILES',1),self.assertRaises(ValueError):self.document()
        with patch.object(model,'MAX_WORKSPACE_BYTES',4),self.assertRaises(ValueError):self.document()
        _,citations = self.saved()
        with self.assertRaisesRegex(ValueError,'outside'):integration.load_snapshot(citations[0]['url'].rsplit('/',1)[0]+'/3')

    def test_file_tree_and_flow_links_refer_to_exact_files_and_lines(self):
        doc = self.document()
        rows = model.tree_rows(doc)
        self.assertTrue(any(row['label']=='pkg/' and row['file_index'] is None for row in rows))
        self.assertTrue(any(row['label']=='  worker.py' and row['file_index']==1 for row in rows))
        self.assertEqual(model.resolve_step(doc,1),(1,0))
        graph = ui.flow_rows(doc)
        self.assertIn(('    +-- calls --> [2] Run worker',1,'edge'),graph)
        self.assertTrue(any('pkg/worker.py:L1-2' in row[0] for row in graph))

    def test_file_switch_restores_scroll_search_and_annotation(self):
        doc,_ = self.saved();state = ui.WorkspaceState(doc,0)
        state.view.top,state.view.left,state.view.query = 2,8,'run'
        state.select_file(1);state.view.query='done'
        state.select_file(0)
        self.assertEqual((state.view.top,state.view.left,state.view.query),(2,8,'run'))
        state.select_file(1);self.assertEqual(state.view.query,'done')
        state.next_annotation(1)
        self.assertEqual(state.active,0)

    def test_flow_keyboard_jump_and_tab_cross_file_navigation(self):
        import curses
        state,screen = self.run_screen([ord('g'),curses.KEY_RIGHT,10,ord('q')])
        self.assertEqual((state.active,state.view.annotation,state.mode),(1,0,'code'))
        self.assertTrue(any('AUTHORED FLOW' in c.args[2] for c in screen.addnstr.call_args_list))
        state,_ = self.run_screen([9,ord('q')])
        self.assertEqual(state.active,1)

    def test_flow_selection_tracks_the_open_citation_and_file(self):
        doc,_=self.saved()
        state=ui.WorkspaceState(doc,1)
        self.assertEqual(state.flow_index,1)
        state.select_global(0)
        self.assertEqual(state.flow_index,0)
        state.select_file(1)
        self.assertEqual(state.flow_index,1)

    def test_click_file_tab_and_graph_edge(self):
        import curses
        doc,_ = self.saved()
        tab = next(t for t in ui.file_tabs(doc,0,139) if t['file']==1)
        with patch.object(curses,'getmouse',return_value=(0,tab['col']+2,3,0,curses.BUTTON1_CLICKED)):
            state,_ = self.run_screen([curses.KEY_MOUSE,ord('q')])
        self.assertEqual(state.active,1)
        # The original outline remains available with L.
        with patch.object(curses,'getmouse',return_value=(0,40,9,0,curses.BUTTON1_CLICKED)):
            state,_ = self.run_screen([ord('g'),ord('l'),curses.KEY_MOUSE,ord('q')])
        self.assertEqual((state.active,state.mode),(1,'code'))

    def test_diagram_node_and_outgoing_link_open_correct_source(self):
        import curses
        doc,_ = self.saved()
        state = ui.WorkspaceState(doc,0)
        y,x,rows,cols = ui.layout(30,140,state)['content']
        canvas = diagram(doc,cols)
        node = canvas['nodes'][1]
        # Clicking a card opens the worker and the same global annotation.
        with patch.object(curses,'getmouse',return_value=(0,x+node['x']+2,y+2+node['y']+2,0,curses.BUTTON1_CLICKED)):
            state,_ = self.run_screen([ord('g'),curses.KEY_MOUSE,ord('q')],state)
        self.assertEqual((state.active,state.global_index(),state.mode),(1,1,'code'))
        self.assertTrue(state.highlight)
        # The first card's link opens its target, not the enclosing card.
        port = next(hit for hit in canvas['hits'] if hit['height']==1)
        state = ui.WorkspaceState(doc,0)
        with patch.object(curses,'getmouse',return_value=(0,x+2,y+2+port['y'],0,curses.BUTTON1_CLICKED)):
            state,_ = self.run_screen([ord('g'),curses.KEY_MOUSE,ord('g'),ord('q')],state)
        self.assertEqual((state.active,state.flow_index,state.mode),(1,1,'flow'))
        self.assertTrue(state.highlight)

    def test_blank_diagram_click_does_not_open_a_node(self):
        import curses
        with patch.object(curses,'getmouse',return_value=(0,138,9,0,curses.BUTTON1_CLICKED)):
            state,_ = self.run_screen([ord('g'),curses.KEY_MOUSE,ord('q')])
        self.assertEqual((state.active,state.mode),(0,'flow'))

    def test_diagram_request_round_trips_and_preserves_citation_target(self):
        self.plan['view']='diagram'
        self.plan['flow'][1]['kind']='database'
        self.plan['flow'][1]['group']='Storage layer'
        self.write_plan()
        doc,links=self.saved()
        loaded,index=integration.load_snapshot(links[1]['url'])
        state=ui.WorkspaceState(loaded,index)
        self.assertEqual((state.mode,state.flow_index),('code',1))
        state,_ = self.run_screen([ord('g')],state)
        self.assertTrue(state.open_v2)
        self.assertEqual(loaded['flow'][1]['kind'],'database')
        self.assertEqual(loaded['flow'][1]['group'],'Storage layer')
        self.assertEqual(model.resolve_step(loaded,state.flow_index),(1,0))
        self.assertIn('DATABASE', '\n'.join(diagram(loaded,60)['rows']))
        for key,value in (('view','invalid'),):
            bad=copy.deepcopy(doc);bad[key]=value
            with self.assertRaises(ValueError):model.validate_workspace(bad)
        bad=copy.deepcopy(doc);bad['flow'][0]['kind']='invalid'
        with self.assertRaises(ValueError):model.validate_workspace(bad)
        # Old manifests require neither view nor kind.
        self.assertEqual(self.document()['flow'][0]['kind'],'process')

    def test_diagram_handles_branches_returns_self_edges_and_narrow_canvases(self):
        self.plan['flow'].append(dict(id='again',label='Repeat work',file='pkg/worker.py',annotation='work'))
        self.plan['edges'] += [{'from':'entry','to':'again','label':'branch'},
                              {'from':'worker','to':'entry','label':'return'},
                              {'from':'again','to':'again','label':'retry'}]
        self.write_plan();doc=self.document()
        for width in (29,50,100,180):
            canvas=diagram(doc,width)
            self.assertTrue(all(len(row)<=width for row in canvas['rows']))
            self.assertEqual(len(canvas['nodes']),3)
            rendered='\n'.join(canvas['rows'])
            self.assertIn('↩ [1] return',rendered)
            self.assertIn('↻ [2] retry',rendered)
            ports=[h for h in canvas['hits'] if h['height']==1]
            self.assertEqual([p['target'] for p in ports],[1,2,0,2])
            for port in ports:
                self.assertEqual(hit_node(canvas,port['x']+1,port['y']),port['target'])
            for node in canvas['nodes']:
                self.assertEqual(hit_node(canvas,node['x']+2,node['y']+2),node['index'])
        self.assertIsNone(hit_node(canvas,179,0))

    def test_diagram_uses_responsive_columns_and_spatial_navigation(self):
        doc=self.document()
        doc['edges'][0]['label']='calls worker with input'
        for i in range(2,8):
            doc['flow'].append(dict(doc['flow'][1],id='component'+str(i),label='Component '+str(i)))
            doc['edges'].append({'from':doc['flow'][i-1]['id'],'to':doc['flow'][i]['id'],'label':'next'})
        narrow=diagram(doc,50)
        wide=diagram(doc,180)
        self.assertEqual(narrow['columns'],1)
        self.assertGreaterEqual(wide['columns'],4)
        self.assertGreater(len({node['x'] for node in wide['nodes']}),1)
        self.assertLess(len(wide['rows']),len(narrow['rows']))
        self.assertIn('calls worker with input','\n'.join(wide['rows']))
        self.assertEqual(move_node(wide,0,'right'),1)
        below=move_node(wide,0,'down')
        self.assertGreater(below,0)
        self.assertEqual(move_node(wide,below,'up'),0)
        for i,step in enumerate(doc['flow']): step['group']='Group '+str(i//2+1)
        dashboard=diagram(doc,180,compact=True,sidebar=True)
        rendered='\n'.join(dashboard['rows'])
        self.assertTrue(dashboard['compact'])
        self.assertTrue(dashboard['sidebar'])
        self.assertIn('PIPELINE STEPS',rendered)
        self.assertIn('① Start request',rendered)

    def test_v2_diagram_stage_and_component_semantic_zoom(self):
        doc = self.document()
        doc['flow'][0]['group'] = 'Intake'
        doc['flow'][1]['group'] = 'Execution'
        doc['flow'][0]['short_label'] = 'Start'
        doc['edges'][0]['style'] = 'solid'  # visual style has no semantic effect
        doc['edges'][0]['label'] = 'calls worker with input'
        overview, meta = render_v2(doc, width=100, root_dir=doc['root'])
        overview_text = plain(overview)
        self.assertIn('STAGES · click to zoom', overview_text)
        self.assertIn('STAGE HANDOFFS', overview_text)
        self.assertIn('[1]→[2] calls worker', overview_text)
        self.assertNotIn('calls worker with input', overview_text)
        self.assertNotIn('01a→02a', overview_text)
        self.assertIn('Start', overview_text)
        label = next(label for label in meta['relationship_labels'] if label['index'] == 0)
        refs = [part for part in label['parts'] if part['text'] in ('[1]', '[2]')]
        from code_style import EVIDENCE_RGB, evidence_slot
        self.assertEqual([part['text'] for part in refs], ['[1]', '[2]'])
        self.assertEqual(refs[0]['color'], EVIDENCE_RGB[evidence_slot(1)])
        self.assertEqual(refs[1]['color'], EVIDENCE_RGB[evidence_slot(2)])
        self.assertEqual([node['address'] for node in meta['nodes']], ['01a', '02a'])
        self.assertEqual(meta['stage_routes'], 1)
        self.assertEqual(meta['source_ports'][0]['index'], 0)
        self.assertEqual(meta['source_ports'][0]['address'], '01a')
        self.assertEqual(meta['crossing_policy'], 'orthogonal-lanes')
        self.assertEqual(meta['labeled_route_edges'], meta['routed_edge_ids'])
        edge_hit = meta['edge_hits'][-1]
        self.assertEqual(hit_v2_target(meta, edge_hit['x'], edge_hit['y']),
                         ('edge', 'edge:0'))
        edge_detail, edge_meta = render_v2(doc, width=100, root_dir=doc['root'],
                                           focus='edge:0')
        self.assertIn('CONNECTION HIGHLIGHT · [1] → [2]', plain(edge_detail))
        self.assertEqual(sum(node['highlighted'] for node in edge_meta['nodes']), 2)
        self.assertIn('CONNECTION DETAIL', edge_detail)
        self.assertEqual(edge_meta['focus_edge'], 0)
        self.assertIsNone(parent_v2_focus(doc, edge_meta))
        self.assertEqual(v2_focus_position('edge', 'edge:0', 37), ('edge:0', 37))
        self.assertEqual(v2_focus_position('stage', 'Execution', 37), ('Execution', 0))
        wide_detail, wide_meta = render_v2(doc, width=280, root_dir=doc['root'])
        self.assertEqual(wide_meta['width'], 280)
        self.assertIn('Start', wide_detail)
        stage = meta['stage_hits'][1]
        self.assertEqual(hit_v2_target(meta, stage['x'], stage['y']),
                         ('stage', 'Execution'))

        _, focused = render_v2(doc, width=100, root_dir=doc['root'], focus='Execution')
        self.assertEqual((focused['focus_group'], len(focused['nodes'])), ('Execution', 1))
        node = focused['node_hits'][0]
        self.assertEqual(hit_v2_target(focused, node['x'], node['y']),
                         ('node', 'worker'))

        detail, detailed = render_v2(doc, width=100, root_dir=doc['root'], focus='worker')
        self.assertIn('SOURCE EVIDENCE', detail)
        self.assertIn('return "done"', detail)
        self.assertNotIn('browser screenshot', detail)
        self.assertIn('DIRECT CONNECTIONS', detail)
        self.assertIn('calls', detail)
        self.assertEqual(detailed['focus_node'], 1)
        source = detailed['source_hits'][0]
        self.assertEqual(hit_v2_target(detailed, source['x'], source['y']),
                         ('source', 1))
        self.assertEqual(parent_v2_focus(doc, detailed), 'Execution')
        self.assertIsNone(parent_v2_focus(doc, focused))

    def test_evidence_and_diagram_share_citation_numbers_and_colors(self):
        from code_style import EVIDENCE_RGB, evidence_slot
        doc = self.document()
        _,meta = render_v2(doc, width=100, root_dir=doc['root'])
        nodes = [row[0] for row in ui.flow_rows(doc) if row[2]=='node']
        self.assertEqual(len(nodes), len(meta['nodes']))
        for node,row in zip(meta['nodes'],nodes):
            self.assertIn(f"[{node['citation']}]",row)
            self.assertEqual(node['citation_index'],node['citation']-1)
            self.assertEqual(node['color'],EVIDENCE_RGB[evidence_slot(node['citation'])])

    def test_remote_source_url_drives_github_line_links(self):
        commit = 'a' * 40
        url = f'https://github.com/acme/repo/blob/{commit}/app.py'
        self.plan['files'][0]['source_url'] = url
        self.write_plan()
        doc = self.document()
        self.assertEqual(model.source_link(doc, doc['files'][0], 3), url + '#L3')
        self.assertEqual(model.source_link(doc, doc['files'][0], 3, 5), url + '#L3-L5')
        _, meta = render_v2(doc, width=100, root_dir=doc['root'])
        node = next(node for node in meta['nodes'] if node['file'] == 'app.py')
        self.assertEqual(node['link'], url + '#L3')
        saved, _ = self.saved()
        self.assertEqual(saved['files'][0]['source_url'], url)

    def test_local_source_link_falls_back_to_file_url(self):
        doc = self.document()
        link = model.source_link(doc, doc['files'][0], 3, 5, doc['root'])
        self.assertTrue(link.startswith('file://'))
        self.assertTrue(link.endswith(':3'))

    def test_remote_source_url_rejects_unsafe_values(self):
        for value in ('file:///etc/passwd',
                      'https://user:pass@github.com/acme/repo/blob/main/app.py',
                      'https://github.com/acme/repo/blob/main/app.py#L1'):
            with self.subTest(value=value):
                self.plan['files'][0]['source_url'] = value
                self.write_plan()
                with self.assertRaises(ValueError):
                    self.document()

    def test_diagram_selection_note_opens_selected_nodes_annotation(self):
        import curses
        state,screen=self.run_screen([ord('g'),curses.KEY_RIGHT,ord('v'),ord('q')])
        self.assertEqual((state.active,state.mode),(1,'note'))
        self.assertTrue(any('[2] Do the work' in c.args[2] for c in screen.addnstr.call_args_list))

    def test_diagram_large_view_scroll_and_selection_remain_navigable(self):
        import curses
        doc,_=self.saved()
        for i in range(12):
            doc['flow'].append(dict(doc['flow'][0],id='extra'+str(i)))
        state=ui.WorkspaceState(doc,0)
        self.assertTrue(state.flow_compact)
        state,_=self.run_screen([ord('g'),curses.KEY_NPAGE,ord('q')],state)
        self.assertGreater(state.flow_top,0)
        self.assertTrue(state.flow_manual)
        state,_=self.run_screen([curses.KEY_RIGHT,ord('q')],state)
        self.assertEqual(state.flow_index,1)
        self.assertFalse(state.flow_manual)

    def test_diagram_dashboard_uses_full_canvas_zoom_and_trace(self):
        doc,_=self.saved()
        for i in range(8):
            doc['flow'].append(dict(doc['flow'][0],id='dashboard'+str(i),group='Demo'))
        state=ui.WorkspaceState(doc,0)
        state.mode='flow'
        boxes=ui.layout(30,140,state)
        self.assertIsNone(boxes['tree'])
        self.assertEqual(boxes['content'][1],0)
        state,_=self.run_screen([ord('+'),ord('f'),ord('a'),ord('q')],state)
        self.assertFalse(state.flow_compact)
        self.assertTrue(state.flow_trace)
        self.assertTrue(state.flow_all_edges)

    def test_sgr_file_tab_click_and_context_file_navigation(self):
        import curses
        doc,_ = self.saved()
        tab = next(t for t in ui.file_tabs(doc,0,139) if t['file']==1)
        packet = f"\x1b[<0;{tab['col']+3};4M"
        state,_ = self.run_screen(list(map(ord,packet+'q')))
        self.assertEqual(state.active,1)
        # Context files are browsable even without a citation of their own.
        state,_ = self.run_screen([ord(']'),ord(']'),ord('v'),9,ord('q')])
        self.assertEqual(state.active,0)

    def test_tree_click_opens_exact_file(self):
        import curses
        doc,_ = self.saved()
        row = next(i for i,r in enumerate(model.tree_rows(doc)) if r['file_index']==1)
        with patch.object(curses,'getmouse',return_value=(0,8,5+row,0,curses.BUTTON1_CLICKED)):
            state,_ = self.run_screen([curses.KEY_MOUSE,ord('q')])
        self.assertEqual(state.active,1)

    def test_selected_file_tabs_and_note_keep_global_citation_numbers(self):
        doc,_ = self.saved()
        state = ui.WorkspaceState(doc,1)
        _,screen = self.run_screen([ord('q')],state)
        rendered='\n'.join(call.args[2] for call in screen.addnstr.call_args_list)
        self.assertIn('②  DO THE WORK',rendered)
        self.assertIn('╭'+'─'*34+'╮',rendered)
        self.assertIn('╰'+'─'*34+'╯',rendered)
        self.assertIn('[ COPY ]',rendered)
        self.assertIn('◀',rendered)
        _,screen = self.run_screen([ord('v'),ord('q')],state)
        self.assertTrue(any('[2] Do the work' in c.args[2] for c in screen.addnstr.call_args_list))
        tabs=ui.file_tabs(doc,1,139)
        self.assertEqual([t['file'] for t in tabs],[0,1,2])

    def test_card_layout_keeps_selected_and_visible_notes_inside_canvas(self):
        file = self.document()['files'][0]
        file['annotations'] += [dict(file['annotations'][0],start_line=4,end_line=4,label='Second note')]
        cards = ui.annotation_cards(file,1,0,5,23,36)
        self.assertEqual([c['annotation'] for c in cards],[0,1])
        self.assertGreater(cards[1]['y'],cards[0]['y']+cards[0]['height'])
        self.assertLessEqual(cards[-1]['y']+cards[-1]['height'],28)
        # On a short canvas the selected card stays complete, with an explicit
        # way to read the rest, rather than losing its bottom/COPY control.
        file['annotations'][1]['note'] = 'Long explanation. '*100
        cards = ui.annotation_cards(file,1,0,5,7,30)
        self.assertEqual(len(cards),1)
        self.assertEqual(cards[0]['annotation'],1)
        self.assertIn('V full note',cards[0]['lines'][-1])
        self.assertEqual(cards[0]['y']+cards[0]['height'],12)

    def test_card_copy_accepts_curses_and_sgr_clicks(self):
        import curses
        doc,_ = self.saved()
        # Worker card: x=103, y=5, one note row, COPY at row 9.
        events = ([curses.KEY_MOUSE,ord('q')],list(map(ord,'\x1b[<0;111;10Mq')))
        for keys in events:
            state = ui.WorkspaceState(doc,1)
            with self.subTest(keys=keys),patch.object(curses,'getmouse',return_value=(0,110,9,0,curses.BUTTON1_CLICKED)),patch.object(integration,'copy_to_clipboard') as copied:
                _,screen = self.run_screen(keys,state)
            copied.assert_called_once()
            self.assertTrue(copied.call_args.args[0].startswith('[2] Do the work'))
            self.assertIn('return "done"',copied.call_args.args[0])
            self.assertEqual(state.copied,1)
            self.assertTrue(any('[ COPIED ]' in c.args[2] for c in screen.addnstr.call_args_list))

    def test_card_click_activates_highlight_and_zero_clears_it(self):
        import curses
        doc,_ = self.saved()
        state = ui.WorkspaceState(doc,1)
        with patch.object(curses,'getmouse',return_value=(0,110,7,0,curses.BUTTON1_CLICKED)):
            state,_ = self.run_screen([curses.KEY_MOUSE,ord('q')],state)
        self.assertTrue(state.highlight)
        _,screen = self.run_screen([ord('q')],state)
        rendered='\n'.join(str(c.args[2]) for c in screen.addnstr.call_args_list)
        self.assertIn('HIGHLIGHT ACTIVE',rendered)
        self.assertIn('press 0 to clear highlight',rendered)
        self.assertIn('0 clear highlight',rendered)
        state,screen = self.run_screen([ord('0'),ord('q')],state)
        self.assertFalse(state.highlight)
        self.assertIn('Highlight cleared.',
                      '\n'.join(str(c.args[2]) for c in screen.addnstr.call_args_list))

    def test_diagram_handoff_starts_with_evidence_highlight(self):
        doc,_ = self.saved()
        state = ui.WorkspaceState(doc,0,highlight=True)
        _,screen = self.run_screen([ord('q')],state)
        rendered='\n'.join(str(c.args[2]) for c in screen.addnstr.call_args_list)
        self.assertIn('HIGHLIGHT ACTIVE · [1] Call runner',rendered)
        self.assertIn('0 clear highlight',rendered)

    def test_offscreen_annotation_card_does_not_point_to_unrelated_source(self):
        doc,_ = self.saved()
        file = doc['files'][0]
        file['lines'] += ['unrelated context']*50
        state = ui.WorkspaceState(doc,0)
        state.view.top = 20
        _,screen = self.run_screen([ord('q')],state)
        rendered='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('①  CALL RUNNER',rendered)
        self.assertNotIn('◀',rendered)

    def test_source_overlay_follows_global_citation_colors_across_files(self):
        doc,_ = self.saved()
        palette=({1:10,2:20},{},{'keyword':30,'string':40},
                 {(0,'default'):2560,(0,'keyword'):2562,(0,'string'):2561,
                  (1,'default'):5120,(1,'keyword'):5122,(1,'string'):5121})
        for index,default,keyword in ((0,2560,2562),(1,5120,5122)):
            state=ui.WorkspaceState(doc,index)
            with patch.object(ui,'init_code_palette',return_value=palette):
                _,screen=self.run_screen([ord('q')],state)
            writes=[c.args for c in screen.addnstr.call_args_list]
            code_x=ui.layout(30,140,state)['content'][1]+11
            fills=[c for c in writes if c[1]==code_x and c[2].isspace()
                   and len(c[2])==c[3] and c[4]==default]
            expected_rows=[7] if index==0 else [5,6]
            self.assertEqual([c[0] for c in fills],expected_rows)
            if index==0:
                # The uncited import keeps ordinary syntax colors and no fill.
                self.assertTrue(any(c[0]==5 and c[2]=='from' and c[4]==30 for c in writes))
            else:
                # File-local annotation 0 is global citation 2, so its source
                # and syntax must use the second overlay color, not the first.
                self.assertTrue(any(c[2]=='def' and c[4]==keyword for c in writes))
                self.assertTrue(any(c[2]=='"done"' and c[4]==5121 for c in writes))

    def test_blank_cited_lines_receive_overlay_after_horizontal_scroll(self):
        doc,_=self.saved()
        file=doc['files'][1]
        file['lines'][1]=''
        state=ui.WorkspaceState(doc,1)
        state.view.left=80
        with patch.object(ui,'init_code_palette',return_value=({},{},{},{(1,'default'):5120})):
            _,screen=self.run_screen([ord('q')],state)
        code_x=ui.layout(30,140,state)['content'][1]+11
        fills=[c.args for c in screen.addnstr.call_args_list if c.args[1]==code_x and c.args[2].isspace() and c.args[4]==5120]
        self.assertEqual([c[0] for c in fills],[5,6])
        # Fill is clipped to the code column, leaving arrow gutter and cards clear.
        self.assertTrue(all(c[1]+c[3]<=96 for c in fills))

    def test_note_page_down_moves_by_viewport(self):
        import curses
        doc,_ = self.saved()
        doc['files'][0]['annotations'][0]['note']='Long note sentence. '*500
        state=ui.WorkspaceState(doc,0)
        state,_=self.run_screen([ord('v'),curses.KEY_NPAGE,ord('q')],state)
        self.assertGreater(state.view.note_top,10)

    def test_active_tab_visible_and_responsive_tree_layout(self):
        doc,_ = self.saved();state = ui.WorkspaceState(doc,1)
        doc['files'][0]['title']='a'*500
        for width in (50,80,100,140):
            tabs = ui.file_tabs(doc,1,width-1)
            self.assertTrue(any(t['file']==1 for t in tabs))
            boxes = ui.layout(24,width,state)
            self.assertIsNotNone(boxes['content'])
            if width<100:self.assertIsNone(boxes['tree'])
            else:self.assertIsNotNone(boxes['tree'])
        state.tree_overlay=True
        self.assertIsNone(ui.layout(24,60,state)['content'])

    def test_ctrl_enter_requests_truecolor_diagram(self):
        state, _ = self.run_screen(list(map(ord, '\x1b[13;5u')))
        self.assertTrue(state.open_v2)

    def test_fragmented_paste_does_not_switch_files_or_quit(self):
        state,_ = self.run_screen(list(map(ord,'\x1b[200~x'))+[-1]+list(map(ord,'q]\x1b[201~rq')))
        self.assertEqual(state.active,0)
        self.assertEqual(state.marks[0],'reviewed')

    def test_copied_evidence_keeps_the_global_citation_number(self):
        doc,_=self.saved();state=ui.WorkspaceState(doc,1)
        with patch.object(integration,'copy_to_clipboard') as copied:
            self.run_screen([ord('y'),ord('q')],state)
        copied.assert_called_once()
        self.assertTrue(copied.call_args.args[0].startswith('[2] Do the work'))

    def test_cli_creates_linked_workspace_and_plain_excerpt(self):
        result = subprocess.run([sys.executable,str(SCRIPTS/'pageguide.py'),'workspace',str(self.manifest),'--json'],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        links = json.loads(result.stdout)
        result = subprocess.run([sys.executable,str(SCRIPTS/'herdr_integration.py'),'show',links[1]['url'],'--plain'],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('pkg/worker.py : L1-2',result.stdout)
        self.assertIn('return "done"',result.stdout)

    def test_cli_cleans_marked_github_mirror_only_after_snapshot_success(self):
        task = self.root/'github-run'
        sources = task/'sources'
        sources.mkdir(parents=True)
        (sources/'app.py').write_text('print("saved")\n', encoding='utf-8')
        commit = 'a'*40
        requested_url = 'https://github.com/acme/widget'
        (task/'github.json').write_text(json.dumps(dict(
            kind='github-source', commit=commit, requested_url=requested_url)), encoding='utf-8')
        (task/'.pageguide-github-mirror').write_text(json.dumps(dict(
            kind='pageguide-github-mirror', version=1, commit=commit,
            requested_url=requested_url)), encoding='utf-8')
        plan = dict(version=1, title='GitHub snapshot', root='sources', files=[dict(
            path='app.py', annotations=[dict(id='saved', start_line=1, end_line=1,
                label='Saved line', note='The snapshot retains this line.', quote='print("saved")')])])
        manifest = task/'workspace.json'
        manifest.write_text(json.dumps(plan), encoding='utf-8')
        result = subprocess.run([
            sys.executable, str(SCRIPTS/'pageguide.py'), 'workspace', str(manifest),
            '--json', '--cleanup-github-mirror'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        links = json.loads(result.stdout)
        self.assertFalse(task.exists())
        shown = subprocess.run([
            sys.executable, str(SCRIPTS/'herdr_integration.py'), 'show', links[0]['url'], '--plain'],
            capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn('print("saved")', shown.stdout)

        task.mkdir()
        sources = task/'sources'
        sources.mkdir()
        (sources/'app.py').write_text('print("saved")\n', encoding='utf-8')
        (task/'github.json').write_text(json.dumps(dict(
            kind='github-source', commit=commit, requested_url=requested_url)), encoding='utf-8')
        (task/'.pageguide-github-mirror').write_text(json.dumps(dict(
            kind='pageguide-github-mirror', version=1, commit=commit,
            requested_url=requested_url)), encoding='utf-8')
        plan['files'][0]['annotations'][0]['quote'] = 'missing quote'
        manifest.write_text(json.dumps(plan), encoding='utf-8')
        failed = subprocess.run([
            sys.executable, str(SCRIPTS/'pageguide.py'), 'workspace', str(manifest),
            '--json', '--cleanup-github-mirror'], capture_output=True, text=True)
        self.assertNotEqual(failed.returncode, 0)
        self.assertTrue(task.exists())

    @unittest.skipUnless(os.name=='posix','Requires a Unix PTY')
    def test_real_pty_switches_files_opens_diagram_and_closes(self):
        import fcntl,pty,select,termios,time
        _,links = self.saved()
        master,slave = pty.openpty()
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',30,140,0,0))
        process = subprocess.Popen([sys.executable,str(SCRIPTS/'herdr_integration.py'),'show',links[0]['url']],stdin=slave,stdout=slave,stderr=slave,env=dict(os.environ,TERM='xterm-256color'))
        os.close(slave)
        output=b''
        def until(needle):
            nonlocal output
            deadline=time.monotonic()+5
            while needle not in output and time.monotonic()<deadline:
                if select.select([master],[],[],.1)[0]:
                    try:output+=os.read(master,65536)
                    except OSError:break
            self.assertIn(needle,output)
        try:
            until(b'CODE WORKSPACE')
            os.write(master,b']');until(b'pkg/worker.py')
            os.write(master,b'g');until(b'AUTHORED FLOW')
            os.write(master,b'q')
            deadline=time.monotonic()+5
            while process.poll() is None and time.monotonic()<deadline:
                if select.select([master],[],[],.1)[0]:
                    try:output+=os.read(master,65536)
                    except OSError:break
            self.assertEqual(process.wait(timeout=2),0)
        finally:
            if process.poll() is None:process.kill();process.wait()
            os.close(master)


if __name__=='__main__':unittest.main()

"""Web evidence keeps an image canvas across typing, mouse input and details."""
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/pageguide/scripts'))
import herdr_integration as integration
import web_evidence as web


def document():
    return dict(path='saved.txt',source_url='https://example.com/cart',captured_at='2026-10-21T19:00:00+00:00',
                lines=['URL: https://example.com/cart','Cart','Bananas quantity 2'],
                annotations=[dict(start_line=3,end_line=3,label='Cart quantity',note='Two bananas are in this fixture cart.',quote='Bananas quantity 2')])


def screen_with(keys,width=120,height=30):
    screen=MagicMock()
    screen.getmaxyx.return_value=(height,width)
    screen.getch.side_effect=keys
    return screen


class WebEvidenceTests(unittest.TestCase):
    def run_screen(self,screen,state=None,graphics=None,doc=None):
        import curses
        state=state or web.WebState()
        graphics=graphics or {'annotated':MagicMock()}
        with patch.object(curses,'curs_set'),patch.object(curses,'mousemask'):
            web.run_web(screen,doc or document(),state,graphics)
        return state,graphics

    def test_details_never_replace_the_image(self):
        for width in (40,60,100,140):
            for height in (16,24,40):
                for details in (False,True):
                    _,top=web.toolbar(width,False,True)
                    layout=web.workspace_layout(height,width,top,details)
                    image=layout['image'];panel=layout['details']
                    self.assertIsNotNone(image)
                    self.assertGreater(image[2],0);self.assertGreater(image[3],0)
                    self.assertLessEqual(image[0]+image[2],height-2)
                    if panel:
                        iy,ix,ih,iw=image;py,px,ph,pw=panel
                        self.assertTrue(ix+iw<=px or px+pw<=ix or iy+ih<=py or py+ph<=iy)

    def test_typing_and_tabs_keep_the_image_without_deleting_it(self):
        import curses
        screen=screen_with([ord('a'),ord('r'),ord('c'),9,ord('/'),ord('q')])
        state,graphics=self.run_screen(screen)
        self.assertEqual(graphics['annotated'].draw.call_count,6)
        graphics['annotated'].hide.assert_not_called()
        self.assertFalse(state.details)
        self.assertTrue(any('WEB EVIDENCE' in call.args[2] for call in screen.addnstr.call_args_list))
        self.assertFalse(any('reviewed' in call.args[2] for call in screen.addnstr.call_args_list))

    def test_text_help_and_image_recovery_keep_canvas(self):
        screen=screen_with([ord('t'),ord('?'),ord('+'),ord('v'),ord('q')])
        state,graphics=self.run_screen(screen)
        self.assertEqual(graphics['annotated'].draw.call_count,5)
        self.assertFalse(state.details)
        self.assertEqual(state.zoom,1)
        self.assertEqual(state.focus,'image')
        self.assertTrue(any('Bananas quantity 2' in c.args[2] for c in screen.addnstr.call_args_list))
        self.assertTrue(any('saved webpage' in c.args[2] for c in screen.addnstr.call_args_list))

    def test_mouse_click_on_image_does_not_change_view(self):
        import curses
        screen=screen_with([curses.KEY_MOUSE,ord('q')])
        with patch.object(curses,'getmouse',return_value=(0,10,10,0,curses.BUTTON1_CLICKED)):
            state,graphics=self.run_screen(screen)
        self.assertFalse(state.details)
        self.assertEqual(graphics['annotated'].draw.call_count,2)
        graphics['annotated'].hide.assert_not_called()

    def test_clickable_details_button_keeps_image(self):
        import curses
        hits,_=web.toolbar(120,False,False)
        button=next(h for h in hits if h['action']=='d')
        screen=screen_with([curses.KEY_MOUSE,ord('q')])
        with patch.object(curses,'getmouse',return_value=(0,button['col']+1,button['row'],0,curses.BUTTON1_CLICKED)):
            state,graphics=self.run_screen(screen)
        self.assertTrue(state.details)
        self.assertEqual(graphics['annotated'].draw.call_count,2)
        self.assertGreater(graphics['annotated'].draw.call_args.args[2],0)

    def test_original_comparison_keeps_canvas_and_zoom(self):
        screen=screen_with([ord('+'),ord('o'),ord('o'),ord('q')])
        annotated,original=MagicMock(),MagicMock()
        state,graphics=self.run_screen(screen,graphics={'annotated':annotated,'original':original})
        self.assertEqual(annotated.draw.call_count,3)
        self.assertEqual(original.draw.call_count,1)
        self.assertGreater(original.draw.call_args.kwargs['zoom'],1)
        self.assertFalse(state.original)

    def test_frames_animate_play_pause_step_and_speed(self):
        import curses
        frames=[MagicMock(),MagicMock(),MagicMock()]
        # idle tick auto-advances; Right steps+pauses; ] faster; [ slower; Space resumes; q quits.
        screen=screen_with([-1,curses.KEY_RIGHT,ord(']'),ord('['),ord(' '),ord('q')])
        state=web.WebState(playing=True,delay=600)
        with patch.object(curses,'curs_set'),patch.object(curses,'mousemask'):
            web.run_web(screen,document(),state,{'annotated':MagicMock()},frames=frames)
        self.assertEqual(state.frame,2)        # tick 0->1, Right 1->2
        self.assertTrue(state.playing)         # Space resumed after the step paused it
        self.assertEqual(state.delay,601)      # ] (600->400) then [ (400->601)
        self.assertTrue(frames[0].draw.called and frames[1].draw.called and frames[2].draw.called)

    def test_web_and_code_route_to_different_viewers(self):
        code_doc = dict(path='tasks.py', title='tasks.py', source='run()\n', lines=['run()'],
                        annotations=[dict(start_line=1, end_line=1, label='Run', note='Entry.', quote='run()')])
        with patch('workspace_evidence.view_workspace') as workspace,patch.object(web,'view_web') as browser:
            integration.view_terminal(code_doc,0)
            workspace.assert_called_once();browser.assert_not_called()
            self.assertEqual(workspace.call_args.args[0]['kind'], 'workspace')
            integration.view_terminal({'source_url':'https://example.com'},0)
            integration.view_terminal({'screenshot':{'width':1}},0)
            self.assertEqual(browser.call_count,2)
            self.assertEqual(workspace.call_count,1)

    def test_crop_and_full_image_switch_keep_saved_pixels_visible(self):
        doc=document();doc['detail_screenshot']={'fixture':True}
        doc['evidence_region']=dict(x=1,y=2,width=3,height=4)
        full,crop=MagicMock(),MagicMock()
        screen=screen_with([ord('c'),ord('+'),ord('v'),ord('q')])
        state,_=self.run_screen(screen,graphics={'annotated':full,'crop':crop},doc=doc)
        self.assertEqual(full.draw.call_count,2)
        self.assertEqual(crop.draw.call_count,2)
        self.assertFalse(state.crop);self.assertEqual(state.zoom,1)
        self.assertTrue(any('[C Crop]' in call.args[2] for call in screen.addnstr.call_args_list))
        full.hide.assert_called_once();crop.hide.assert_called_once()

    def test_cropped_citation_opens_with_the_selected_region(self):
        doc=document();doc['screenshot']={'fixture':'full'};doc['detail_screenshot']={'fixture':'crop'}
        with patch.dict(web.os.environ,{'PAGEGUIDE_IMAGES':'on'}),patch.object(web.evidence_image,'KittyImage'),patch.object(web,'run_web') as rendered,patch.object(web,'run_terminal',side_effect=lambda fn:fn(MagicMock())):
            web.view_web(doc,0)
        self.assertTrue(rendered.call_args.args[2].crop)

    def test_pdf_original_comparison_returns_to_full_highlighted_page(self):
        doc=document();doc['pdf_evidence']={'page':6}
        doc['detail_screenshot']={'fixture':True}
        full,original,crop=MagicMock(),MagicMock(),MagicMock()
        screen=screen_with([ord('o'),ord('v'),ord('c'),ord('t'),ord('q')])
        state,_=self.run_screen(screen,state=web.WebState(crop=True),
            graphics={'annotated':full,'original':original,'crop':crop},doc=doc)
        self.assertTrue(state.crop);self.assertFalse(state.original)
        self.assertEqual(original.draw.call_count,1)
        self.assertEqual(full.draw.call_count,1)
        self.assertTrue(any('PDF EVIDENCE' in c.args[2] for c in screen.addnstr.call_args_list))

    def test_slide_opens_full_page_and_keeps_crop_and_original_available(self):
        doc=document();doc['pdf_evidence']={'page':2,'page_count':4,'document_kind':'slides'}
        doc['screenshot']={'fixture':'full'};doc['detail_screenshot']={'fixture':'crop'}
        with patch.dict(web.os.environ,{'PAGEGUIDE_IMAGES':'on'}),patch.object(web.evidence_image,'KittyImage'),patch.object(web,'run_web') as rendered,patch.object(web,'run_terminal',side_effect=lambda fn:fn(MagicMock())):
            web.view_web(doc,0)
        state=rendered.call_args.args[2]
        self.assertFalse(state.crop)
        full,crop,original=MagicMock(),MagicMock(),MagicMock()
        screen=screen_with([ord('c'),ord('v'),ord('o'),ord('v'),ord('q')])
        self.run_screen(screen,state=state,doc=doc,graphics={'annotated':full,'crop':crop,'original':original})
        self.assertEqual(full.draw.call_count,3)
        self.assertEqual(crop.draw.call_count,1)
        self.assertEqual(original.draw.call_count,1)
        self.assertFalse(state.crop);self.assertFalse(state.original)
        rendered='\n'.join(c.args[2] for c in screen.addnstr.call_args_list)
        self.assertIn('SLIDE EVIDENCE',rendered)
        self.assertIn('Slide 2/4 | Full slide (highlighted)',rendered)

    def test_first_idle_frame_reuploads_once_without_zoom_or_screen_erase(self):
        screen=screen_with([-1,ord('q')])
        state,graphics=self.run_screen(screen)
        image=graphics['annotated']
        self.assertEqual(image.draw.call_count,2)
        self.assertTrue(image.draw.call_args.kwargs['force_upload'])
        self.assertEqual(image.draw.call_args.kwargs['zoom'],1)
        self.assertEqual(screen.erase.call_count,1)
        self.assertIn(180,[call.args[0] for call in screen.timeout.call_args_list])
        self.assertEqual(screen.timeout.call_args_list[-1].args,(-1,))

    def test_resize_resends_pixels_and_key_input_cancels_startup_timer(self):
        import curses
        screen=screen_with([curses.KEY_RESIZE,ord('d'),ord('q')])
        state,graphics=self.run_screen(screen)
        image=graphics['annotated']
        self.assertTrue(image.draw.call_args_list[1].kwargs['force_upload'])
        self.assertEqual(image.draw.call_count,3)
        self.assertEqual(screen.timeout.call_args_list[-1].args,(-1,))

    def test_unsupported_zoom_restores_fit_with_explanation(self):
        screen=screen_with([ord('+'),ord('q')])
        image=MagicMock()
        image.draw.side_effect=[None,ValueError('Unsupported PNG format'),None]
        state,_=self.run_screen(screen,graphics={'annotated':image})
        self.assertEqual(state.zoom,1)
        self.assertEqual(image.draw.call_count,3)
        self.assertTrue(any('Zoom unavailable:' in call.args[2] for call in screen.addnstr.call_args_list))


if __name__=='__main__':unittest.main()

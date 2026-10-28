"""Apple Calendar demo integration."""
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/pageguide/scripts'
sys.path.insert(0, str(SCRIPTS))
import calendar_evidence as calendar


class CalendarEvidenceTests(unittest.TestCase):
    def test_reproducible_shell_demo_has_text_and_screenshot_evidence(self):
        script = ROOT / 'examples/calendar-events-demo.sh'
        text = script.read_text(encoding='utf-8')
        self.assertIn('TEXT EVIDENCE', text)
        self.assertIn('SCREENSHOT EVIDENCE', text)
        result = subprocess.run(['sh', '-n', str(script)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_schedule_has_ten_half_hour_events_tomorrow(self):
        now = datetime(2026, 10, 27, 22, 0, tzinfo=timezone.utc)
        events = calendar.schedule(now)
        self.assertEqual(len(events), 10)
        self.assertEqual(events[0]['title'], 'PageGuide Demo Event 01')
        self.assertEqual((events[0]['start'].hour, events[0]['start'].minute), (9, 0))
        self.assertEqual(events[0]['end'] - events[0]['start'], calendar.timedelta(minutes=30))
        self.assertEqual(events[-1]['start'].hour, 18)

    def test_script_uses_a_dedicated_calendar_and_no_attendees_or_alerts(self):
        events = calendar.schedule(datetime(2026, 10, 27, 22, 0, tzinfo=timezone.utc))
        source = calendar.calendar_script(events)
        self.assertEqual(source.count('make new event with properties'), 10)
        self.assertIn('make new calendar with properties {name:calendarName}', source)
        self.assertIn('no attendees or alerts', source)
        self.assertIn('pass --force to replace them', source)
        self.assertNotIn('attendee', source.lower().replace('no attendees', ''))

    def test_evidence_has_one_checked_annotation_per_event(self):
        events = calendar.schedule(datetime(2026, 10, 27, 22, 0, tzinfo=timezone.utc))
        result = dict(calendar='PageGuide Demo', events=[dict(index=e['index'], title=e['title'],
            start=e['start'].isoformat(timespec='minutes'), end=e['end'].isoformat(timespec='minutes'))
            for e in events])
        document = calendar.evidence_document(result)
        self.assertEqual(len(document['annotations']), 10)
        self.assertEqual(document['annotations'][0]['start_line'], 2)
        self.assertEqual(document['annotations'][-1]['start_line'], 11)
        self.assertIn('PageGuide Demo Event 10', document['annotations'][-1]['quote'])

    def test_run_demo_launches_calendar_and_reports_ten_events(self):
        now = datetime(2026, 10, 27, 22, 0, tzinfo=timezone.utc)
        completed = subprocess.CompletedProcess(['osascript'], 0, stdout='PageGuide Demo', stderr='')
        with patch.object(calendar.sys, 'platform', 'darwin'), \
                patch.object(calendar.shutil, 'which', return_value='/usr/bin/tool'), \
                patch.object(calendar.subprocess, 'run', return_value=completed) as run:
            result = calendar.run_demo(now=now)
        self.assertEqual(result['event_count'], 10)
        self.assertEqual(run.call_args_list[0].args[0], ['open', '-a', 'Calendar'])
        self.assertEqual(run.call_args_list[1].args[0], ['osascript', '-'])

    @unittest.skipUnless(sys.platform == 'darwin', 'AppleScript compilation requires macOS')
    def test_generated_applescript_compiles(self):
        events = calendar.schedule(datetime(2026, 10, 27, 22, 0, tzinfo=timezone.utc))
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / 'calendar.applescript'
            source.write_text(calendar.calendar_script(events), encoding='utf-8')
            result = subprocess.run(['osacompile', '-o', str(Path(temp) / 'calendar.scpt'), str(source)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()

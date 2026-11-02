"""Create a private Apple Calendar demo and cite each created event."""
import argparse
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

CALENDAR_NAME = 'PageGuide Demo'
EVENT_PREFIX = 'PageGuide Demo Event '
EVENT_COUNT = 10


def applescript_string(value):
    return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"') + '"'


def schedule(now=None):
    """Return ten local half-hour events, hourly from 09:00 tomorrow."""
    now = (now or datetime.now().astimezone()).astimezone()
    start = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    return [dict(index=i, title=f'{EVENT_PREFIX}{i:02d}', start=start + timedelta(hours=i - 1),
                 end=start + timedelta(hours=i - 1, minutes=30))
            for i in range(1, EVENT_COUNT + 1)]


def calendar_script(events, calendar_name=CALENDAR_NAME, force=False):
    first = events[0]['start']
    month = first.strftime('%B')
    lines = [
        f'set calendarName to {applescript_string(calendar_name)}',
        f'set eventPrefix to {applescript_string(EVENT_PREFIX)}',
        f'set replaceExisting to {"true" if force else "false"}',
        'tell application "Calendar"',
        '  activate',
        '  if exists calendar calendarName then',
        '    set targetCalendar to calendar calendarName',
        '  else',
        '    set targetCalendar to make new calendar with properties {name:calendarName}',
        '  end if',
        '  tell targetCalendar',
        '    set managedEvents to every event whose summary starts with eventPrefix',
        '    if (count of managedEvents) > 0 then',
        '      if replaceExisting then',
        '        repeat with managedEvent in managedEvents',
        '          delete managedEvent',
        '        end repeat',
        '      else',
        '        error "PageGuide demo events already exist; pass --force to replace them."',
        '      end if',
        '    end if',
        '  end tell',
        '  set baseDate to current date',
        f'  set year of baseDate to {first.year}',
        f'  set month of baseDate to {month}',
        f'  set day of baseDate to {first.day}',
        f'  set hours of baseDate to {first.hour}',
        f'  set minutes of baseDate to {first.minute}',
        '  set seconds of baseDate to 0',
        '  tell targetCalendar',
    ]
    for event in events:
        offset = int((event['start'] - first).total_seconds())
        lines.extend([
            f'    set eventStart to baseDate + {offset}',
            '    set eventEnd to eventStart + (30 * minutes)',
            '    make new event with properties {'
            f'summary:{applescript_string(event["title"])}, start date:eventStart, '
            f'end date:eventEnd, description:{applescript_string("Created by the PageGuide Calendar demo; no attendees or alerts.")}'
            '}',
        ])
    lines.extend(['  end tell', '  reload calendars', 'end tell', 'return calendarName'])
    return '\n'.join(lines) + '\n'


def evidence_document(result):
    lines = ['Event\tStart\tEnd\tCalendar']
    annotations = []
    for event in result['events']:
        line = '\t'.join((event['title'], event['start'], event['end'], result['calendar']))
        lines.append(line)
        number = len(lines)
        annotations.append(dict(start_line=number, end_line=number,
                                label=event['title'], quote=line, kind='evidence',
                                note=(f"Created in the {result['calendar']} calendar from "
                                      f"{event['start']} to {event['end']}; no attendees or alerts.")))
    source = '\n'.join(lines) + '\n'
    return dict(title='Apple Calendar demo events', path='-', source=source, lines=lines,
                annotations=annotations, glossary=[],
                sha256=hashlib.sha256(source.encode()).hexdigest())


def save_evidence(result, screenshot=False):
    from herdr_integration import save_snapshot
    image = result.get('screenshot') if screenshot else None
    return save_snapshot(evidence_document(result), screenshot=image)


def run_demo(calendar_name=CALENDAR_NAME, force=False, now=None):
    if sys.platform != 'darwin':
        raise ValueError('Apple Calendar integration requires macOS.')
    if not isinstance(calendar_name, str) or not calendar_name.strip():
        raise ValueError('Calendar name must be nonempty.')
    if not shutil.which('osascript') or not shutil.which('open'):
        raise ValueError('macOS open and osascript commands are required.')
    events = schedule(now)
    subprocess.run(['open', '-a', 'Calendar'], check=True, capture_output=True)
    last_error = ''
    for attempt in range(3):
        if attempt:
            time.sleep(1)
        result = subprocess.run(['osascript', '-'], input=calendar_script(events, calendar_name, force),
                                text=True, capture_output=True)
        if result.returncode == 0:
            break
        last_error = (result.stderr or result.stdout).strip()
    else:
        raise ValueError('Calendar automation failed: ' + last_error)
    return dict(kind='calendar-demo', version=1, calendar=calendar_name,
                event_count=len(events), events=[dict(index=e['index'], title=e['title'],
                    start=e['start'].isoformat(timespec='minutes'),
                    end=e['end'].isoformat(timespec='minutes')) for e in events])


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pageguide.py calendar', description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    demo = sub.add_parser('demo', help='Create ten private demo events and terminal evidence')
    demo.add_argument('--calendar', default=CALENDAR_NAME, help='Calendar used for the demo')
    demo.add_argument('--force', action='store_true', help='Replace existing PageGuide demo events')
    demo.add_argument('--cite', action='store_true', help='Save terminal evidence for every event')
    demo.add_argument('--screenshot', action='store_true',
                      help='Capture the Calendar window and open evidence visually')
    demo.add_argument('--json', action='store_true', help='Print result metadata as JSON')
    args = parser.parse_args(argv)
    try:
        result = run_demo(args.calendar, force=args.force)
        if args.screenshot:
            from macos_screenshot import capture_front_window
            result.update(capture_front_window('Calendar'))
        citations = save_evidence(result) if args.cite or args.screenshot else []
        screenshot_citations = save_evidence(result, screenshot=True) if args.screenshot else []
        if args.json:
            print(json.dumps(dict(result, citations=citations,
                                  screenshot_citations=screenshot_citations), ensure_ascii=True))
        else:
            print(f"Created {result['event_count']} events in calendar: {result['calendar']}")
            for event in result['events']:
                citation = citations[event['index'] - 1]['url'] if citations else ''
                image = screenshot_citations[event['index'] - 1]['url'] if screenshot_citations else ''
                suffix = f'  text: {citation}' if citation else ''
                suffix += f'  screenshot: {image}' if image else ''
                print(f"{event['index']:02d}. {event['title']}  {event['start']} - {event['end']}{suffix}")
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print('pageguide calendar: ' + str(exc), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())

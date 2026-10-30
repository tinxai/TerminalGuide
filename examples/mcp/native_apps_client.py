#!/usr/bin/env python3
"""Exercise one PageGuide native-app tool through the real MCP stdio protocol."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).with_name('native_apps_server.py').resolve()
TOOLS = {
    'voice-memos': 'voice_memos_demo',
    'voice-memo': 'voice_memo_demo',
    'capcut': 'capcut_demo',
    'stickies': 'stickies_demo',
    'quicktime': 'quicktime_demo',
    'quicktimeplayer': 'quicktime_player_demo',
    'quicktime-player': 'quicktime_player_demo',
    'weather': 'weather_demo',
    'notes': 'notes_demo',
    'note': 'note_demo',
    'chess': 'chess_demo',
}


def result_object(result):
    if getattr(result, 'isError', False):
        message = '\n'.join(getattr(item, 'text', '') for item in result.content)
        raise RuntimeError('MCP tool failed: ' + message)
    structured = getattr(result, 'structuredContent', None)
    if structured:
        return structured.get('result', structured)
    for item in result.content:
        text = getattr(item, 'text', None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
    raise RuntimeError('MCP tool did not return a JSON object.')


async def run(app, info_only=False, allow_private_window=False, guide_path='auto'):
    parameters = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = [tool.name for tool in listed.tools]
            required = {'native_apps_test_info', 'live_arrow_guide', *TOOLS.values()}
            missing = required.difference(names)
            if missing:
                raise RuntimeError('MCP server omitted tools: ' + ', '.join(sorted(missing)))
            info = result_object(await session.call_tool('native_apps_test_info', {}))
            if info_only:
                return {'protocol_check': 'passed', 'tools': names, 'info': info}
            arguments = {'guide_path': guide_path}
            if app in ('voice-memos', 'voice-memo', 'capcut'):
                arguments['allow_private_window'] = allow_private_window
            result = result_object(await session.call_tool(TOOLS[app], arguments))
            expected_status = 'awaiting_user' if guide_path == 'manual' else 'completed'
            expected_completed = guide_path != 'manual'
            if (result.get('task_completed') is not expected_completed
                    or result.get('status') != expected_status):
                raise RuntimeError('Native app MCP task failed: ' + json.dumps(result))
            return {'protocol_check': 'passed', 'tools': names, 'result': result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', choices=tuple(TOOLS))
    parser.add_argument('--info-only', action='store_true')
    parser.add_argument('--allow-private-window', action='store_true')
    parser.add_argument('--guide-path', choices=('manual', 'auto'), default='auto')
    args = parser.parse_args(argv)
    payload = asyncio.run(run(args.app, args.info_only, args.allow_private_window,
                              args.guide_path))
    print(json.dumps(payload, indent=2))
    if args.info_only:
        return 0
    result = payload['result']
    print('\nNormal PageGuide text evidence:')
    for citation in result['text_evidence']:
        print(f"- {citation['label']}: {citation['url']}")
    print('\nNative application screenshot evidence:')
    for citation in result['screenshot_evidence']:
        print(f"- {citation['label']}: {citation['url']}")
    print(f"\nGuide path: {result['guide_path']} ({result['status']})")
    if result['guide_path'] == 'manual':
        for citation in result.get('bundle_evidence', []):
            print('Bundled walkthrough: ' + citation['url'])
        checkpoint = result['evidence_views']['guide_manual'].get('checkpoint')
        if checkpoint:
            print('Stop here: ' + checkpoint['label'])
            print("Reply 'done' after completing it, or 'allow' to authorize that exact action.")
    print('\nInspectable MCP steps:')
    for step in result.get('steps', []):
        print(f"{step['index']}. {step['label']}")
        for citation in step['text_evidence']:
            print(f"   text: {citation['url']}")
        for citation in step['screenshot_evidence']:
            print(f"   screenshot: {citation['url']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

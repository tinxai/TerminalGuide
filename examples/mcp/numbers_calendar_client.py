#!/usr/bin/env python3
"""Exercise Numbers/Calendar tools through the real MCP stdio protocol."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).with_name('numbers_calendar_server.py').resolve()
TOOLS = {
    'numbers': 'numbers_demo',
    'numbers-lowest': 'numbers_lowest_revenue_demo',
    'numbers-highest': 'numbers_highest_revenue_demo',
    'calendar': 'calendar_demo',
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


async def run(app, info_only=False):
    parameters = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = [tool.name for tool in listed.tools]
            required = {'numbers_calendar_test_info', *TOOLS.values()}
            missing = required.difference(names)
            if missing:
                raise RuntimeError('MCP server omitted tools: ' + ', '.join(sorted(missing)))
            info = result_object(await session.call_tool('numbers_calendar_test_info', {}))
            if info_only:
                return {'protocol_check': 'passed', 'tools': names, 'info': info}
            if app == 'numbers':
                result = result_object(await session.call_tool('numbers_demo', {'select': 'lowest'}))
            else:
                result = result_object(await session.call_tool(TOOLS[app], {}))
            if not result.get('task_completed') or result.get('status') != 'completed':
                raise RuntimeError('Numbers/Calendar MCP task failed: ' + json.dumps(result))
            return {'protocol_check': 'passed', 'tools': names, 'result': result}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('app', choices=tuple(TOOLS))
    parser.add_argument('--info-only', action='store_true')
    args = parser.parse_args(argv)
    payload = asyncio.run(run(args.app, args.info_only))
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

#!/usr/bin/env python3
"""Exercise the PageGuide Scratch MCP server through the real stdio protocol."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).with_name("scratch_server.py").resolve()


def result_object(result):
    if getattr(result, "isError", False):
        message = "\n".join(getattr(item, "text", "") for item in result.content)
        raise RuntimeError("MCP tool failed: " + message)
    structured = getattr(result, "structuredContent", None)
    if structured:
        # FastMCP wraps typed function output under `result` in some SDK versions.
        return structured.get("result", structured)
    for item in result.content:
        text = getattr(item, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                continue
    raise RuntimeError("MCP tool did not return a JSON object.")


async def run(headed=False, info_only=False):
    parameters = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = [tool.name for tool in listed.tools]
            required = {"scratch_test_info", "open_scratch_editor"}
            missing = required.difference(names)
            if missing:
                raise RuntimeError("MCP server omitted tools: " + ", ".join(sorted(missing)))
            info = result_object(await session.call_tool("scratch_test_info", {}))
            if info.get("transport") != "stdio":
                raise RuntimeError("Unexpected MCP server identity response.")
            if info_only:
                return {"protocol_check": "passed", "tools": names, "info": info}
            result = result_object(await session.call_tool(
                "open_scratch_editor", {"headed": headed}))
            if not result.get("task_completed") or result.get("status") != "completed":
                raise RuntimeError("Scratch MCP task failed: " + json.dumps(result))
            return {"protocol_check": "passed", "tools": names, "result": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headed", action="store_true", help="Show Chromium while the MCP tool runs")
    parser.add_argument("--info-only", action="store_true", help="Check MCP initialization/list/call without browsing")
    args = parser.parse_args()
    payload = asyncio.run(run(args.headed, args.info_only))
    print(json.dumps(payload, indent=2))
    if args.info_only:
        return 0
    result = payload["result"]
    print("\nPageGuide evidence (Ctrl-click inside Herdr):")
    for section in ("probe_evidence", "final_evidence"):
        for citation in result.get(section, {}).get("citations", []):
            print(f"- {citation['label']}: {citation['url']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

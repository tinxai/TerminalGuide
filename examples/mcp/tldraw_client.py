#!/usr/bin/env python3
"""Run the tldraw evidence test through a real MCP stdio client connection."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).with_name("tldraw_server.py").resolve()


def result_object(result):
    if getattr(result, "isError", False):
        message = "\n".join(getattr(item, "text", "") for item in result.content)
        raise RuntimeError("MCP tool failed: " + message)
    structured = getattr(result, "structuredContent", None)
    if structured:
        return structured.get("result", structured)
    for item in result.content:
        text = getattr(item, "text", None)
        if text:
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                continue
    raise RuntimeError("MCP tool did not return JSON.")


async def run(headed=False, info_only=False, architecture=False):
    parameters = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(parameters) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = [tool.name for tool in listed.tools]
            required = {"tldraw_test_info", "create_evidence_flow", "create_pageguide_architecture"}
            if not required.issubset(names):
                raise RuntimeError("tldraw MCP tools are incomplete: " + repr(names))
            info = result_object(await session.call_tool("tldraw_test_info", {}))
            if info.get("server") != "pageguide-tldraw":
                raise RuntimeError("Unexpected tldraw MCP server identity.")
            if info_only:
                return {"protocol_check": "passed", "tools": names, "info": info}
            tool = "create_pageguide_architecture" if architecture else "create_evidence_flow"
            result = result_object(await session.call_tool(tool, {"headed": headed}))
            if result.get("status") != "completed" or not result.get("task_completed"):
                raise RuntimeError("tldraw MCP task failed: " + json.dumps(result))
            expected_shapes = ({"geo": 5, "text": 5, "arrow": 5} if architecture
                               else {"geo": 2, "text": 2, "arrow": 1})
            if result.get("shape_counts") != expected_shapes:
                raise RuntimeError("tldraw MCP result failed shape verification.")
            if result.get("frame_count", 0) < (10 if architecture else 3):
                raise RuntimeError("tldraw MCP result did not record a multi-frame build.")
            interactive = result.get("interactive_diagram", {})
            interactive_citations = interactive.get("citations", [])
            expected_nodes, expected_edges = (5, 5) if architecture else (2, 1)
            if (interactive.get("nodes"), interactive.get("edges")) != (expected_nodes, expected_edges):
                raise RuntimeError("tldraw graph was not converted into the expected interactive diagram.")
            if not interactive_citations or not all(
                    item.get("url", "").startswith("https://pageguide.invalid/evidence/")
                    for item in interactive_citations):
                raise RuntimeError("Interactive tldraw diagram did not return PageGuide citations.")
            gif_path = Path(result.get("gif_path", ""))
            if not gif_path.is_file() or gif_path.read_bytes()[:6] not in (b"GIF89a", b"GIF87a"):
                raise RuntimeError("tldraw MCP result did not write a readable build.gif.")
            return {"protocol_check": "passed", "tools": names, "result": result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--info-only", action="store_true")
    parser.add_argument("--architecture", action="store_true",
                        help="Draw PageGuide's current five-node architecture instead of the small smoke graph")
    args = parser.parse_args()
    payload = asyncio.run(run(args.headed, args.info_only, args.architecture))
    print(json.dumps(payload, indent=2))
    if not args.info_only:
        result = payload["result"]
        print(f"\nAnimated PageGuide evidence: {result.get('frame_count')} frames "
              "(watch the agent build and verify the diagram).")
        print("Ctrl-click a citation inside Herdr to play it once and hold the completed drawing.")
        # Print every URL alone on its own line so the terminal never wraps it in
        # the middle; a label on the same line pushes a long URL past the right
        # edge and only its first fragment stays Ctrl-clickable in Herdr.
        for citation in result.get("evidence", {}).get("citations", []):
            print(f"\n{citation['label']}:")
            print(citation["url"])
        interactive = result.get("interactive_diagram", {})
        print("\nInteractive terminal diagram converted from the verified tldraw drawing")
        print("(Ctrl-click, then arrows + Enter; G toggles source/diagram, L toggles outline):")
        for citation in interactive.get("citations", [])[:1]:
            print(citation["url"])
        gif_path = result.get("gif_path")
        if gif_path:
            print("\nShareable one-shot animation (open in a browser or Finder):")
            print(gif_path)
            print("The GIF stays on its final frame. In PageGuide, press or click U Replay to watch again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

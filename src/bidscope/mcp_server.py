"""MCP server over stdio. The same eight services as the REST API, no logic of its own.
Run: PYTHONPATH=src python -m bidscope.mcp_server"""
import asyncio
import json
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from . import __version__
from .officials import NeedFullName
from .services import TOOL_SPECS, BadInput, BidScope, NotFound, run_tool


def build(svc):
    async def list_tools(_ctx, _params):
        return types.ListToolsResult(tools=[types.Tool.model_validate({"name": t["name"], "description": t["description"], "inputSchema": t["parameters"], "annotations": {"readOnlyHint": True}}) for t in TOOL_SPECS])

    async def call_tool(_ctx, params):
        try: out, bad = await asyncio.to_thread(run_tool, svc, params.name, params.arguments or {}, svc.default_company), False
        except (BadInput, NotFound, NeedFullName) as e: out, bad = {"error": str(e)}, True
        return types.CallToolResult.model_validate({"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False)}], "structuredContent": out, "isError": bad})

    return Server("bidscope-ai", version=__version__, instructions="Archived, already awarded DPWH contracts used for practice. Demo companies are FICTIONAL. Eligibility comes only from screen_bidders and assess_bid; a flag asks for a human check and is not proof of wrongdoing.", on_list_tools=list_tools, on_call_tool=call_tool)


async def main():
    server = build(BidScope())
    async with stdio_server() as (r, w): await server.run(r, w, server.create_initialization_options())


if __name__ == "__main__": asyncio.run(main())

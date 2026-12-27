"""Start the MCP server as a separate process, list its tools, call them, and compare with the REST API. Saves logs/mcp_smoke.log."""
import asyncio, json, os, sys
from pathlib import Path
R = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(R / "src"))
from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from bidscope.api.main import create_app


async def main():
    lines = []; say = lambda *a: (print(*a), lines.append(" ".join(map(str, a))))
    async with stdio_client(StdioServerParameters(command=sys.executable, args=["-m", "bidscope.mcp_server"], env={**os.environ, "PYTHONPATH": str(R / "src")})) as (r, w), ClientSession(r, w) as s:
        i = await s.initialize(); say("connected to", json.loads(i.model_dump_json(by_alias=True))["serverInfo"]["name"])
        tools = [t.name for t in (await s.list_tools()).tools]; say(len(tools), "tools:", ", ".join(tools)); assert len(tools) == 8
        async def call(n, a): x = await s.call_tool(n, a); d = json.loads(x.content[0].text); return d, json.loads(x.model_dump_json(by_alias=True)).get("isError")
        mcp, _ = await call("assess_bid", {"contract_id": "25HG0006"}); say("assess_bid 25HG0006 ->", mcp["data"]["recommendation"])
        with TestClient(create_app(llm=None)) as c: rest = c.post("/v1/assessments/bid", json={"contract_id": "25HG0006"}).json()
        same = mcp["data"] == rest["data"]; say("same data as POST /v1/assessments/bid:", same); assert same
        mcp, _ = await call("screen_bidders", {"contract_id": "25HG0006"}); c = mcp["data"]["counts"]; say("screen_bidders 25HG0006, fictional bidders ->", c["qualified"], "qualified,", c["needs_review"], "need review,", c["not_qualified"], "not qualified")
        with TestClient(create_app(llm=None)) as a: rest = a.post("/v1/screening/bidders", json={"contract_id": "25HG0006"}).json()
        same = mcp["data"] == rest["data"]; say("same data as POST /v1/screening/bidders:", same); assert same
        d, _ = await call("screen_company", {"company": "Habagat Builders"}); say("screen_company Habagat Builders (FICTIONAL) ->", d["data"]["status"])
        d, _ = await call("check_official_name", {"name": "Juan Dela Cruz"}); say("check_official_name Juan Dela Cruz ->", d["data"]["message"])
        d, bad = await call("check_official_name", {"name": "Dela Cruz"}); say("check_official_name with a surname only -> error", bad, d["error"]); assert bad
        d, _ = await call("search_regulations", {"query": "What is the VAT rate on cement?"}); say("search_regulations VAT question ->", d["data"]["message"])
        d, bad = await call("get_contract", {"contract_id": "99ZZ9999"}); say("get_contract with an unknown ID -> error", bad, d["error"]); assert bad
    (R / "logs/mcp_smoke.log").write_text("\n".join(lines) + "\n")
asyncio.run(main())

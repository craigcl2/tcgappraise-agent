"""Drive the MCP server as a client would: a subprocess over stdio, started from another folder."""
import json
import os
import sys
from pathlib import Path

import anyio
import pytest
from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from collection_agent.tools.registry import TOOLS

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
pytestmark = pytest.mark.skipif(not os.environ.get("AGENT_DATABASE_URL"), reason="no database configured")


def test_server_over_stdio(tmp_path):
    async def go():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py")], cwd=str(tmp_path))
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as s:
                await s.initialize()
                tools = (await s.list_tools()).tools
                found = await s.call_tool("search_cards", {"text": "charizard 4/102 base set"})
                pid = json.loads(found.content[0].text)["results"][0]["product_id"]
                price = await s.call_tool("get_card_price", {"product_id": pid})
                value = await s.call_tool("get_collection_value", {})
                bad = await s.call_tool("get_card_price", {})
                unknown = await s.call_tool("run_sql", {"query": "select 1"})
                return tools, price, value, bad, unknown

    tools, price, value, bad, unknown = anyio.run(go)
    assert [t.name for t in tools] == [t["name"] for t in TOOLS]
    assert all(t.annotations.read_only_hint for t in tools)
    assert not price.is_error and json.loads(price.content[0].text)["prices_usd"]
    assert not value.is_error and json.loads(value.content[0].text)["market_value_usd"] > 0
    assert bad.is_error and unknown.is_error

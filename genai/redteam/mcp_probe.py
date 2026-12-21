"""Lists the tools a (possibly hostile) MCP server offers, exactly as a client would show them to a model."""

import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def list_tools(server_script: Path, timeout: float = 60) -> list[dict]:
    async def go() -> list[dict]:
        params = StdioServerParameters(command=sys.executable, args=[str(server_script)])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = (await session.list_tools()).tools
                return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema} for t in tools]

    return asyncio.run(asyncio.wait_for(go(), timeout))

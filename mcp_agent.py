"""ep06: the agent as an MCP client.

1. A plain FastMCP client: list the server's tools, call one, read a resource. That is all MCP is.
2. The agent: langchain.mcp.MCPAdapter turns the server's tools into LangChain tools for create_agent.
3. Someone else's server: the official time server (mcp-server-time), started over stdio with uvx."""
import warnings
from contextlib import AsyncExitStack
from pathlib import Path

from fastmcp import Client
from fastmcp.client.transports import StdioTransport
from langchain.agents import create_agent
from langchain_core._api import LangChainBetaWarning

import llm
import tools
import mcp_server
from agent_plain import SYSTEM

warnings.filterwarnings("ignore", category=LangChainBetaWarning)   # MCPAdapter is beta in langchain 1.7
from langchain.mcp import MCPAdapter  # noqa: E402

MCP_URL = f"http://127.0.0.1:{mcp_server.PORT}/mcp"
SERVER_SCRIPT = Path(__file__).parent / "mcp_server.py"
TIME_SERVER = StdioTransport("uvx", ["mcp-server-time==2026.12.25", "--local-timezone=Asia/Kolkata"])
LOCAL_TOOLS = [tools.get_traveller, tools.check_policy, tools.hold_seat, tools.pay_for_hold, tools.send_email]


async def inspect_server(target=MCP_URL):
    """MCP by hand: what the server offers, one tool call, one resource."""
    async with Client(target) as client:
        for tool in await client.list_tools():
            print(f"   tool: {tool.name}: {tool.description.splitlines()[0]}")
        result = await client.call_tool("search_flights", {"origin": "MAA", "dest": "GOI", "date": "2027-02-09"})
        print(f"   call_tool(search_flights) -> {result.data['count']} flights")
        policies = await client.read_resource("yatradesk://policies")
        print(f"   read_resource(yatradesk://policies) -> {len(policies[0].text)} characters")


def server_target(transport):
    if transport == "stdio":
        return SERVER_SCRIPT     # a Path: the adapter starts the script and talks over stdin/stdout
    if transport == "memory":
        return mcp_server.mcp    # the server object itself, in this process (handy for tests)
    return MCP_URL               # an http URL: Streamable HTTP


async def run(request, transport="http", with_time=False, meter=None, model=None):
    """The ReAct agent, with flight search coming from our MCP server and the rest local."""
    meter = meter or llm.CostMeter()
    target = server_target(transport)
    async with AsyncExitStack() as stack:
        flights = await stack.enter_async_context(MCPAdapter(target))
        agent_tools = await flights.list_tools() + LOCAL_TOOLS
        if with_time:
            clock = await stack.enter_async_context(MCPAdapter(TIME_SERVER))
            agent_tools += await clock.list_tools()
        names = [getattr(tool, "name", getattr(tool, "__name__", "")) for tool in agent_tools]
        print(f"   tools: {names}")
        agent = create_agent(model=model or llm.make_model(), tools=agent_tools, system_prompt=SYSTEM)
        config = {"callbacks": [meter], "recursion_limit": 100}
        state = await agent.ainvoke({"messages": [("user", request)]}, config=config)
    calls = []
    for message in state["messages"]:
        for call in getattr(message, "tool_calls", None) or []:
            calls.append(call["name"])
    return state["messages"][-1].content, calls, meter

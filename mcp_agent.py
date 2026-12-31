"""ep06: the agent as an MCP client.

1. A plain FastMCP client: list the server's tools, call one, read a resource.
2. The agent: MCPAdapter turns the server's tools into LangChain tools for create_agent.
3. Someone else's server: the official time server (mcp-server-time), started with uvx.
4. The same agent on a real flight API: duffel_server.py (Duffel's test mode)."""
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

# MCPAdapter is beta in langchain 1.7
warnings.filterwarnings("ignore", category=LangChainBetaWarning)
from langchain.mcp import MCPAdapter  # noqa: E402

MCP_URL = f"http://127.0.0.1:{mcp_server.PORT}/mcp"
SERVER_SCRIPT = Path(__file__).parent / "mcp_server.py"
TIME_SERVER = StdioTransport(
    "uvx", ["mcp-server-time==2026.12.25", "--local-timezone=Asia/Kolkata"]
)
LOCAL_TOOLS = [
    tools.get_traveller,
    tools.check_policy,
    tools.hold_seat,
    tools.pay_for_hold,
    tools.send_email,
]

# With Duffel, holding and paying also come from the server.
# Our policy only knows the sample fares in rupees, so check_policy stays out.
DUFFEL_SCRIPT = Path(__file__).parent / "duffel_server.py"
DUFFEL_LOCAL_TOOLS = [tools.get_traveller, tools.send_email]
DUFFEL_SYSTEM = f"""You are YatraDesk, a company travel desk. Today is {tools.now():%A %d %B %Y}.
Book a trip in this order: look up the traveller, search flights, hold a seat, pay for the hold,
then email the traveller a confirmation with the booking reference.
Never invent flights. If you cannot book, say why in one short paragraph."""


async def inspect_server(target=MCP_URL):
    """MCP by hand: what the server offers, one tool call, one resource."""
    async with Client(target) as client:
        for tool in await client.list_tools():
            print(f"   tool: {tool.name}: {tool.description.splitlines()[0]}")
        trip = {"origin": "MAA", "dest": "GOI", "date": "2027-02-09"}
        result = await client.call_tool("search_flights", trip)
        print(f"   call_tool(search_flights) -> {result.data['count']} flights")
        policies = await client.read_resource("yatradesk://policies")
        print(f"   read_resource(yatradesk://policies) -> {len(policies[0].text)} characters")


def server_target(transport):
    if transport == "stdio":
        return SERVER_SCRIPT     # a Path: the adapter starts the script and talks over stdin/stdout
    if transport == "memory":
        return mcp_server.mcp    # the server object itself, in this process (handy for tests)
    return MCP_URL               # an http URL: Streamable HTTP


async def run(request, transport="http", with_time=False, duffel=False,
              meter=None, model=None):
    """The ReAct agent, with flight search coming from our MCP server and the rest local."""
    meter = meter or llm.CostMeter()
    target = server_target(transport)
    local_tools = LOCAL_TOOLS
    system = SYSTEM
    if duffel:
        target = DUFFEL_SCRIPT
        local_tools = DUFFEL_LOCAL_TOOLS
        system = DUFFEL_SYSTEM
    async with AsyncExitStack() as stack:
        flights = await stack.enter_async_context(MCPAdapter(target))
        agent_tools = await flights.list_tools() + local_tools
        if with_time:
            clock = await stack.enter_async_context(MCPAdapter(TIME_SERVER))
            agent_tools += await clock.list_tools()
        names = []
        for tool in agent_tools:
            if hasattr(tool, "name"):
                names.append(tool.name)
            else:
                names.append(tool.__name__)
        print(f"   tools: {names}")
        agent = create_agent(
            model=model or llm.make_model(),
            tools=agent_tools,
            system_prompt=system,
        )
        config = {"callbacks": [meter], "recursion_limit": 100}
        state = await agent.ainvoke({"messages": [("user", request)]}, config=config)
    calls = []
    for message in state["messages"]:
        for call in getattr(message, "tool_calls", None) or []:
            calls.append(call["name"])
    return state["messages"][-1].content, calls, meter

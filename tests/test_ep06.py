"""ep06: our MCP server in-process, and the agent using its tools through MCPAdapter, with a scripted model."""
import asyncio

import mcp_agent
from fake_llm import ScriptedModel, tool_call


def test_server_lists_and_answers():
    asyncio.run(mcp_agent.inspect_server(mcp_agent.server_target("memory")))


def test_agent_calls_a_tool_over_mcp():
    fake = ScriptedModel(replies=[
        tool_call("search_flights", {"origin": "MAA", "dest": "GOI", "date": "2027-02-09"}, "s1"),
        "Three flights.",
    ])
    reply, calls, meter = asyncio.run(mcp_agent.run("Chennai to Goa", "memory", model=fake))
    assert reply == "Three flights."
    assert calls == ["search_flights"]
    tool_result = fake.seen[-1][-1]
    assert '"count":3' in str(tool_result.content).replace(" ", "")

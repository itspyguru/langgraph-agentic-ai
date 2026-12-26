"""ep06: YatraDesk's flight search as an MCP server, built with FastMCP.
Any MCP client (our agent, Claude Desktop, an IDE) can now discover and call these tools.

    python mcp_server.py           speak MCP over stdin/stdout (a client starts us as a subprocess)
    python mcp_server.py --http    an HTTP server on http://127.0.0.1:8811/mcp (Streamable HTTP)"""
import json
import sys

from fastmcp import FastMCP

import tools

PORT = 8811
mcp = FastMCP("yatradesk-flights", instructions="Flight search over YatraDesk's fake airline data.")


@mcp.tool
def search_flights(origin: str, dest: str, date: str) -> dict:
    """Find flights from origin to dest on one date.
    origin and dest are airport codes like DEL, BOM, BLR. date is YYYY-MM-DD."""
    return tools.search_flights(origin, dest, date)


@mcp.tool
def flight_details(flight_id: str) -> dict:
    """Everything about one flight: times, minutes in the air, and each fare's price, seats and refund rule."""
    flight = tools.FLIGHTS.get(flight_id)
    if flight is None:
        return {"error": f"flight {flight_id} not found"}
    return flight


@mcp.resource("yatradesk://policies")
def travel_policies() -> str:
    """The company travel policy, as text a client can read."""
    return json.dumps(list(tools.POLICIES.values()), ensure_ascii=False, indent=2)


if __name__ == "__main__":
    if "--http" in sys.argv:
        mcp.run(transport="http", host="127.0.0.1", port=PORT)
    else:
        mcp.run(show_banner=False)   # stdio: keep stderr quiet for the client

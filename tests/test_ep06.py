"""ep06: our MCP server in-process, and the agent using its tools through MCPAdapter, with a scripted model."""
import asyncio

import duffel_server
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


class FakeResponse:
    def __init__(self, data, status_code=200):
        self.status_code = status_code
        self.data = data

    def json(self):
        return self.data


def make_offer(offer_id, airline, amount):
    segment = {"marketing_carrier_flight_number": "1421", "departing_at": "2027-02-09T06:11:00",
               "arriving_at": "2027-02-09T07:44:00"}
    return {"id": offer_id, "owner": {"iata_code": airline, "name": airline}, "total_amount": amount,
            "total_currency": "USD", "slices": [{"segments": [segment]}]}


def test_duffel_search_keeps_the_test_airline_cheapest_first(monkeypatch):
    offers = [make_offer("o1", "ZZ", "100.00"), make_offer("o2", "AI", "10.00"), make_offer("o3", "ZZ", "55.72")]
    monkeypatch.setenv("DUFFEL_TOKEN", "duffel_test_x")
    monkeypatch.setattr(duffel_server.requests, "request",
                        lambda *args, **kwargs: FakeResponse({"data": {"offers": offers}}, 201))
    result = duffel_server.search_flights("MAA", "GOI", "2027-02-09")
    assert [flight["offer_id"] for flight in result["flights"]] == ["o3", "o1"]


def test_duffel_never_uses_a_live_token(monkeypatch):
    monkeypatch.setenv("DUFFEL_TOKEN", "duffel_live_x")
    monkeypatch.setattr(duffel_server.requests, "request", lambda *args, **kwargs: 1 / 0)
    assert "not a test token" in duffel_server.search_flights("MAA", "GOI", "2027-02-09")["error"]


def test_duffel_errors_reach_the_model_as_text(monkeypatch):
    monkeypatch.setenv("DUFFEL_TOKEN", "duffel_test_x")
    monkeypatch.setattr(duffel_server.requests, "request",
                        lambda *args, **kwargs: FakeResponse({"errors": [{"message": "date is in the past"}]}, 422))
    assert duffel_server.pay_for_hold("ord_1") == {"error": "date is in the past"}

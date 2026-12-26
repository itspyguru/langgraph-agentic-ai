"""ep01 without the network: the tools, the plain loop and the graph, with a scripted model."""
import json

from openai.types.chat import ChatCompletionMessage
from openai.types.chat.chat_completion_message_function_tool_call import ChatCompletionMessageFunctionToolCall, Function

import agent_graph
import agent_plain
import tools
from fake_llm import ScriptedModel, tool_call


def test_policy_caps_staff_fare():
    result = tools.check_policy("TR-01", "GW-130", "flexi")
    assert result["allowed"] is False
    assert any(reason.startswith("P-01") for reason in result["reasons"])


def test_business_only_for_directors():
    flight = tools.search_flights("PNQ", "DEL", "2027-02-12")["flights"][0]
    assert tools.check_policy("TR-04", flight["flight_id"], "business")["allowed"] is False
    assert not any("P-02" in r for r in tools.check_policy("TR-03", "GW-121", "business")["reasons"])


def test_book_ahead_rule():
    assert tools.check_policy("TR-02", "SG-102", "saver")["needs_manager_approval"] is False


def test_hold_and_pay():
    hold = tools.hold_seat("SG-102", "saver", "TR-02")
    payment = tools.pay_for_hold(hold["hold_id"])
    assert payment["amount"] == hold["amount"]


def plain_reply(content=None, call=None):
    calls = None
    if call is not None:
        name, args = call
        calls = [ChatCompletionMessageFunctionToolCall(
            id="c1", type="function", function=Function(name=name, arguments=json.dumps(args)))]
    return ChatCompletionMessage(role="assistant", content=content, tool_calls=calls)


def test_plain_loop_runs_tools_then_stops(monkeypatch):
    script = [
        plain_reply(call=("search_flights", {"origin": "MAA", "dest": "GOI", "date": "2027-02-09"})),
        plain_reply(content="Found flights."),
    ]
    stats = {"seconds": 0.1, "tokens_in": 10, "tokens_out": 5, "cost": 0.0}
    monkeypatch.setattr(agent_plain.llm, "chat", lambda messages, tools=None: (script.pop(0), stats))
    reply, totals = agent_plain.run("Chennai to Goa on 9 Feb")
    assert reply == "Found flights."
    assert totals["tool_calls"] == ["search_flights"]
    assert totals["model_calls"] == 2


def test_graph_loop_runs_tools_then_stops(monkeypatch):
    fake = ScriptedModel(replies=[
        tool_call("get_traveller", {"traveller_id": "TR-05"}),
        "Kavya is staff.",
    ])
    monkeypatch.setattr(agent_graph, "model", fake)
    reply, totals = agent_graph.run("Who is TR-05?")
    assert reply == "Kavya is staff."
    assert totals["tool_calls"] == ["get_traveller"]
    assert totals["model_calls"] == 2

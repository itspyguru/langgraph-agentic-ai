"""ep03 with a scripted model: the hand-built limits, the middleware limits, and validation + repair."""
import json

import pytest
from pydantic import ValidationError

import react_agent
import tools
from fake_llm import ScriptedModel, tool_call
from react_agent import BookingResult


def search(n):
    return tool_call("search_flights", {"origin": "PNQ", "dest": "DEL", "date": f"2027-02-{n:02d}"}, f"s{n}")


@pytest.mark.parametrize("kind", ["hand", "middleware"])
def test_model_call_limit_stops_a_runaway(kind):
    fake = ScriptedModel(replies=[search(n % 9 + 3) for n in range(12)])
    run = react_agent.run("cheapest any day", limit_kind=kind, output="hand", model=fake)
    assert run["meter"].calls == react_agent.MAX_MODEL_CALLS
    assert run["stopped"] == "model_call_limit"
    assert run["result"] is None


FINAL = json.dumps({"status": "needs_choice", "traveller_id": "TR-04", "message": "pick a day"})


@pytest.mark.parametrize("kind", ["hand", "middleware"])
def test_search_limit_blocks_the_fourth_search(kind):
    fake = ScriptedModel(replies=[search(3), search(4), search(5), search(6), "Done.", FINAL])
    run = react_agent.run("cheapest any day", limit_kind=kind, output="hand", model=fake)
    tool_results = [m for m in run["state"]["messages"] if m.type == "tool"]
    assert "limit" in str(tool_results[3].content).lower()
    assert "limit" not in str(tool_results[2].content).lower()


def test_validator_catches_a_made_up_price():
    with pytest.raises(ValidationError, match="price 9999 is wrong"):
        BookingResult(status="needs_choice", traveller_id="TR-02", flight_id="SG-102", fare_class="saver",
                      price=9999, message="ok")


def test_validator_catches_a_made_up_payment():
    with pytest.raises(ValidationError, match="not a payment we made"):
        BookingResult(status="booked", traveller_id="TR-02", payment_id="PAY-999", message="ok")


def test_repair_loop_fixes_bad_json():
    real_price = tools.FLIGHTS["SG-102"]["fares"]["saver"]["price"]
    bad = {"status": "needs_choice", "traveller_id": "TR-02", "flight_id": "SG-102", "fare_class": "saver",
           "price": 1, "message": "pick one"}
    good = dict(bad, price=real_price)
    fake = ScriptedModel(replies=["Here are the options.", json.dumps(bad), json.dumps(good)])
    run = react_agent.run("DEL to BOM", limit_kind="none", output="hand", model=fake)
    assert run["repairs"] == 1
    assert run["result"].price == real_price


def test_tool_strategy_retries_invalid_output():
    real_price = tools.FLIGHTS["SG-102"]["fares"]["saver"]["price"]
    args = {"status": "needs_choice", "traveller_id": "TR-02", "flight_id": "SG-102", "fare_class": "saver",
            "price": 1, "message": "pick one"}
    fake = ScriptedModel(replies=[
        tool_call("BookingResult", args, "r1"),
        tool_call("BookingResult", dict(args, price=real_price), "r2"),
    ])
    run = react_agent.run("DEL to BOM", limit_kind="none", output="tool", model=fake)
    assert run["result"].price == real_price
    assert run["meter"].calls == 2


def test_empty_search_reaches_the_model_as_text():
    """The ep03 bug: a tool returning [] became an empty ToolMessage, so the model searched forever."""
    from langgraph.prebuilt.tool_node import msg_content_output
    assert msg_content_output([]) == []          # LangGraph's rule: a list is content blocks, even an empty one
    empty = msg_content_output(tools.search_flights("PNQ", "DEL", "2027-02-03"))
    assert '"count": 0' in empty


def test_recursion_limit_counts_middleware_nodes():
    """Each middleware hook is a graph node, so LangGraph's recursion_limit fills up 5x faster with limits on."""
    agent = react_agent.build_agent("middleware", "tool", ScriptedModel(replies=["hi"]))
    hooks = [name for name in agent.get_graph().nodes if "Middleware" in name]
    assert len(hooks) == 3

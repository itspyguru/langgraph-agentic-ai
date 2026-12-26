"""ep17 offline: the reference answer, the grader, and a deep agent driven by a scripted model (to-dos, the
virtual file system, a sub-agent through the task tool)."""
from deepagents import create_deep_agent
from langchain.agents.middleware import AgentMiddleware, TodoListMiddleware

import deep_agent
import tools
from fake_llm import ScriptedModel, tool_call


def test_reference_finds_the_cheapest_allowed_fare_with_seats():
    expected = deep_agent.reference()
    assert expected["TR-04"] is None                       # Rohan: every Pune-Delhi fare that day is refused
    assert expected["TR-02"] == ("GW-218", "flexi", 11440)  # Aarav: the saver is non-refundable over ₹6,000 (P-04)
    assert expected["TR-05"] == ("SG-196", "saver", 3250)


def test_grade_counts_right_and_wrong_bookings():
    tools.reset()
    expected = deep_agent.reference()
    hold = tools.hold_seat("SG-196", "saver", "TR-05")
    tools.pay_for_hold(hold["hold_id"])
    hold = tools.hold_seat("GW-205", "saver", "TR-04")      # Rohan booked although nothing is allowed
    tools.pay_for_hold(hold["hold_id"])
    result = deep_agent.grade(expected)
    by_traveller = {row["traveller"]: row["right"] for row in result["rows"]}
    assert by_traveller["TR-05"] is True
    assert by_traveller["TR-04"] is False
    assert by_traveller["TR-01"] is False                   # not booked at all
    tools.reset()


def test_deep_agent_plans_delegates_and_writes_a_file():
    tools.reset()
    model = ScriptedModel(replies=[
        tool_call("write_todos", {"todos": [{"content": "Book Kavya", "status": "in_progress"}]}, "t1"),
        tool_call("task", {"description": "Book Kavya Menon (TR-05) MAA to GOI on 2027-02-12, cheapest allowed.",
                           "subagent_type": "booking-agent"}, "k1"),
        # the booking-agent sub-agent runs on the same scripted model: it holds and pays, then reports
        tool_call("hold_seat", {"flight_id": "SG-196", "fare_class": "saver", "traveller_id": "TR-05"}, "h1"),
        tool_call("pay_for_hold", {"hold_id": "H-001"}, "p1"),
        "Booked SG-196 saver, PAY-001.",
        tool_call("write_file", {"file_path": "/bookings.md", "content": "TR-05 SG-196 saver 3250 PAY-001\n"}, "w1"),
        "| Kavya | SG-196 | saver | 3250 | PAY-001 |",
    ])
    agent = deep_agent.make_deep_agent(model)
    state = agent.invoke({"messages": [("user", "Book Kavya")]})
    assert "/bookings.md" in state["files"]
    assert state["todos"][0]["content"] == "Book Kavya"
    assert len(tools.PAYMENTS) == 1
    task_result = [m for m in state["messages"] if m.type == "tool" and m.name == "task"][0]
    assert "PAY-001" in str(task_result.content)
    sub_agent_steps = [m for m in state["messages"] if m.type == "tool" and m.name == "hold_seat"]
    assert sub_agent_steps == []        # the sub-agent's own steps stay out of the main context
    tools.reset()


def test_hard_task_counts_an_overnight_arrival_as_late():
    expected = deep_agent.reference(hard=True)
    assert expected["TR-01"] is None        # the only cheap allowed fare is the 21:30 that lands at 00:15
    assert expected["TR-03"] == ("GW-121", "saver", 5600)
    assert "landing by 11:00" in deep_agent.task_text(hard=True)


def test_deep_agent_has_the_harness_tools():
    seen = []

    class Look(AgentMiddleware):
        def wrap_model_call(self, request, handler):
            seen.extend(getattr(item, "name", None) or item.get("name") for item in request.tools)
            return handler(request)

    agent = create_deep_agent(model=ScriptedModel(replies=["ok"]), tools=deep_agent.BOOKING_TOOLS,
                              middleware=[TodoListMiddleware(), Look()])
    agent.invoke({"messages": [("user", "hi")]})
    assert {"write_todos", "task", "write_file", "read_file", "ls", "pay_for_hold"} <= set(seen)


def test_without_todo_middleware_there_is_no_plan_tool():
    """deepagents 0.7: write_todos is not in the default stack for this model, we add it ourselves."""
    seen = []

    class Look(AgentMiddleware):
        def wrap_model_call(self, request, handler):
            seen.extend(getattr(item, "name", None) or item.get("name") for item in request.tools)
            return handler(request)

    create_deep_agent(model=ScriptedModel(replies=["ok"]), tools=[], middleware=[Look()]).invoke(
        {"messages": [("user", "hi")]})
    assert "write_todos" not in seen
    assert "task" in seen

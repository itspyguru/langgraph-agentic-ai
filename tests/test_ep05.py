"""ep05 against the real Postgres, with the one model call (parse) and the confirmation scripted."""
import uuid

import pytest
from langgraph.types import Command

import booking_flow
import ledger
import llm
import memory
import trip_graph
from fake_llm import ScriptedModel, tool_call
from test_ep02 import FixedParser
from test_ep04 import needs_postgres
from trip_graph import TripRequest

TRIP = TripRequest(traveller_id="TR-05", origin="MAA", dest="GOI", date="2027-02-09")


@pytest.fixture
def scripted(monkeypatch):
    monkeypatch.setattr(trip_graph, "parser", FixedParser(TRIP))
    monkeypatch.setattr(booking_flow, "confirm_model", ScriptedModel(replies=["You're booked!"] * 3))
    ledger.setup()


def book(idempotent, answers):
    thread = f"test-{uuid.uuid4().hex[:8]}"
    meter = llm.CostMeter()
    with memory.postgres_memory() as (checkpointer, store):
        graph = booking_flow.build(checkpointer, idempotent=idempotent)
        state = booking_flow.stream(graph, {"request": "x", "steps": []}, thread, meter)
        for answer in answers:
            assert state.interrupts
            state = booking_flow.stream(graph, Command(resume=answer), thread, meter)
    return state, ledger.holds_for(thread)


@needs_postgres
def test_idempotent_hold_survives_the_rerun(scripted):
    state, holds = book(True, [{"action": "approve"}])
    assert state.values["steps"][-1] == "confirm"
    assert len(holds) == 1


@needs_postgres
def test_naive_hold_happens_twice(scripted):
    state, holds = book(False, [{"action": "approve"}])
    assert len(holds) == 2   # the node ran again on resume, and so did hold_seat()


@needs_postgres
def test_edit_then_approve(scripted):
    state, holds = book(True, [{"action": "edit", "fare_class": "flexi"}, {"action": "approve"}])
    assert state.values["choice"]["fare_class"] == "flexi"
    assert [h["released"] for h in holds] == [True, False]


@needs_postgres
def test_edit_back_to_the_first_fare_holds_a_new_seat(scripted):
    state, holds = book(True, [{"action": "edit", "fare_class": "flexi"}, {"action": "edit", "fare_class": "saver"},
                               {"action": "approve"}])
    assert [h["released"] for h in holds] == [True, True, False]
    assert state.values["hold"]["hold_id"] == f"H-{holds[-1]['id']}"   # the seat we pay for is really held
    assert state.values["payment"]["amount"] == holds[-1]["amount"]


@needs_postgres
def test_reject_releases_and_charges_nothing(scripted):
    state, holds = book(True, [{"action": "reject", "reason": "too early"}])
    assert "payment" not in state.values
    assert holds[0]["released"] is True


@needs_postgres
def test_hitl_middleware_pauses_before_payment():
    fake = ScriptedModel(replies=[
        tool_call("hold_seat", {"flight_id": "JG-185", "fare_class": "saver", "traveller_id": "TR-05"}, "h1"),
        tool_call("pay_for_hold", {"hold_id": "H-001"}, "p1"),
        "Booked.",
    ])
    with memory.postgres_memory() as (checkpointer, store):
        agent = booking_flow.build_agent_with_approval(checkpointer, model=fake)
        config = {"configurable": {"thread_id": f"test-{uuid.uuid4().hex[:8]}"}}
        result = agent.invoke({"messages": [("user", "book it")]}, config, version="v2")
        assert result.interrupts[0].value["action_requests"][0]["name"] == "pay_for_hold"
        result = agent.invoke(Command(resume={"decisions": [{"type": "approve"}]}), config, version="v2")
        assert result.value["messages"][-1].content == "Booked."

"""ep17: Deep Agents. LangChain's `deepagents` package is create_agent plus a harness for long jobs:

    planning      a to-do list the agent writes and ticks off (write_todos, from TodoListMiddleware)
    sub-agents    a `task` tool that hands one piece of work to a sub-agent with a fresh context
    file system   ls / read_file / write_file / edit_file / glob / grep over a virtual disk kept in the graph
                  state (StateBackend), so notes survive while the chat gets summarised

We give it a long trip-planning job, the same job we give ep07's hand-built orchestrator, and compare them on
model calls, tool calls, cost, time and whether the bookings are right. "Right" is computed, not judged:
reference() works out the cheapest fare the policy allows for every leg with plain Python."""
import time

from deepagents import create_deep_agent
from langchain.agents import create_agent
from langchain.agents.middleware import TodoListMiddleware
from langchain_core.callbacks import BaseCallbackHandler

import llm
import multi_agent
import tools
from agent_plain import SYSTEM

LEGS = [
    ("TR-01", "BLR", "DEL", "2027-02-10", "Priya Nair"),
    ("TR-03", "BOM", "DEL", "2027-02-11", "Ananya Iyer"),
    ("TR-04", "PNQ", "DEL", "2027-02-11", "Rohan Mehta"),
    ("TR-02", "DEL", "GOI", "2027-02-12", "Aarav Sharma"),
    ("TR-05", "MAA", "GOI", "2027-02-12", "Kavya Menon"),
]
CITY = {"BLR": "Bengaluru", "BOM": "Mumbai", "PNQ": "Pune", "DEL": "Delhi", "GOI": "Goa", "MAA": "Chennai"}


ARRIVE_BY = "11:00"      # the harder task: the Delhi offsite people must land by 11:00


def arrive_by(dest, hard):
    return ARRIVE_BY if hard and dest == "DEL" else None


def task_text(hard=False):
    lines = ["Plan and book the travel for our Delhi offsite (11 Feb 2027) and the Goa launch (12 Feb 2027):"]
    for i, (traveller_id, origin, dest, day, name) in enumerate(LEGS, start=1):
        line = f"{i}. {name} ({traveller_id}) from {CITY[origin]} to {CITY[dest]} on {day}"
        if arrive_by(dest, hard):
            line += f", landing by {ARRIVE_BY} at the latest"
        lines.append(line + ".")
    lines.append("For each person book the cheapest fare that the travel policy allows and that has seats. If no fare "
                 "is allowed, do not book, and say why. Email each booked traveller their confirmation. Finish with a "
                 "table: traveller, flight, fare class, price, payment id (or why it was not booked), and the total.")
    return "\n".join(lines)


def reference(hard=False):
    """The right answer, by brute force: for every leg, every fare that the policy allows and has a seat."""
    expected = {}
    for traveller_id, origin, dest, day, name in LEGS:
        best = None
        latest = arrive_by(dest, hard)
        for flight in tools.search_flights(origin, dest, day)["flights"]:
            # ep17 bug: "00:15" < "11:00" as text, so our first reference "expected" Priya on the 21:30 that
            # lands after midnight, and marked all four runs wrong. The agents were right. Overnight = late.
            overnight = flight["arrive"] < flight["depart"]
            if latest and (overnight or flight["arrive"] > latest):
                continue
            for fare_class, fare in flight["fares"].items():
                allowed = tools.check_policy(traveller_id, flight["flight_id"], fare_class)["allowed"]
                if allowed and fare["seats"] > 0 and (best is None or fare["price"] < best[2]):
                    best = (flight["flight_id"], fare_class, fare["price"])
        expected[traveller_id] = best
    return expected


def grade(expected):
    """Compare what was paid with the reference, traveller by traveller."""
    paid = {}
    for payment in tools.PAYMENTS.values():
        hold = tools.HOLDS[payment["hold_id"]]
        paid.setdefault(hold["traveller_id"], []).append((hold["flight_id"], hold["fare_class"], hold["amount"]))
    rows = []
    correct = 0
    for traveller_id, best in expected.items():
        got = paid.get(traveller_id, [])
        if best is None:
            right = not got
        else:
            right = got == [best]
        correct += right
        rows.append({"traveller": traveller_id, "expected": best, "paid": got, "right": right})
    emailed = sorted({mail["to"] for mail in tools.OUTBOX})
    return {"correct": correct, "of": len(expected), "rows": rows, "emails": len(tools.OUTBOX), "emailed": emailed,
            "unpaid_holds": len(tools.HOLDS) - len(tools.PAYMENTS)}


class ToolCounter(BaseCallbackHandler):
    """Counts every tool call in the run, the sub-agents' too."""

    def __init__(self):
        self.calls = {}

    def on_tool_start(self, serialized, input_str, **kwargs):
        name = (serialized or {}).get("name", "?")
        self.calls[name] = self.calls.get(name, 0) + 1

    @property
    def total(self):
        return sum(self.calls.values())


BOOKING_TOOLS = list(tools.TOOLS.values())        # the same six tools ep07's booking specialist has

DEEP_PROMPT = SYSTEM + """
You coordinate a group trip. Plan it with write_todos first. Give each traveller's booking to the booking-agent
sub-agent with the task tool (one traveller per task, with their id, route and date). Keep a running record of
every result in /bookings.md (write_file, then edit_file), and build the final table from that file."""


def make_deep_agent(model=None):
    booking_agent = {
        "name": "booking-agent",
        "description": "Books exactly one trip for one traveller: looks them up, searches, checks every fare "
                       "against the policy, holds and pays the cheapest allowed fare with seats, emails them. "
                       "Reports the flight, fare, price and payment id, or why nothing was booked.",
        # the same prompt as ep07's booking specialist, so the comparison is about the harness, not the prompt
        "system_prompt": SYSTEM + "\nYou book exactly one trip. End with one short report: booked or not, and why.",
        "tools": BOOKING_TOOLS,
    }
    return create_deep_agent(
        model=model or llm.make_model(),
        tools=BOOKING_TOOLS,
        system_prompt=DEEP_PROMPT,
        middleware=[TodoListMiddleware()],    # deepagents 0.7 no longer adds the to-do list by itself
        subagents=[booking_agent],
        name="trip_planner",
    )


def make_policy_agent(model=None):
    """ep07's policy desk as it was in ep07: it reads the five company rules (no Postgres library needed)."""
    return create_agent(
        model=model or llm.make_model(),
        tools=[multi_agent.read_policies],
        system_prompt="You answer questions about the company travel policy. Read it first, cite rule ids, "
                      "and answer in at most three sentences.",
        name="policy_agent",
    )


def make_orchestrator(model=None):
    """ep07's hand-built orchestrator: book_trip / ask_policy_desk sub-agents, called as tools."""
    return multi_agent.make_orchestrator(model, booking_agent=multi_agent.make_booking_agent(model),
                                         policy_agent=make_policy_agent(model))


def run(kind, model=None, hard=False):
    tools.reset()
    expected = reference(hard)
    agent = make_deep_agent(model) if kind == "deep" else make_orchestrator(model)
    meter = llm.CostMeter()
    counter = ToolCounter()
    start = time.perf_counter()
    state = agent.invoke({"messages": [("user", task_text(hard))]},
                         config={"callbacks": [meter, counter], "recursion_limit": 300})
    seconds = time.perf_counter() - start
    result = grade(expected)
    result.update({"kind": kind, "hard": hard, "seconds": seconds, "model_calls": meter.calls,
                   "tokens_in": meter.tokens_in, "tokens_out": meter.tokens_out, "cost": meter.cost,
                   "tool_calls": counter.calls, "tool_total": counter.total, "answer": state["messages"][-1].content,
                   "files": sorted(state.get("files", {})), "todos": state.get("todos", [])})
    return result, state

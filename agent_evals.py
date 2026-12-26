"""ep26: evaluating the booking agent, not just its last message.

An agent can say "booked!" and be wrong in three other places: what it did (the trajectory: which tools, in which
order), how it called them (the arguments), and what really happened (the payments and emails in our records).
So every case is checked four ways, all in code ($0 for the checks; the agent's own calls are real):

1. outcome    status, flight and fare against a reference answer worked out in plain Python (ep02's pick())
2. effects    read from tools.PAYMENTS and tools.OUTBOX, never from the model's claim
3. trajectory the tools we expect, in order (a subsequence: extra look-ups are fine), and none that are forbidden
4. tool calls every call's arguments: the right route and date, the signed-in traveller, a fare the policy allows

Synthetic cases: code picks the trips and works out the right answers; Haiku only writes the traveller's message.
A message that lost a fact on the way (the id, the date, a city) is thrown away before it becomes a test."""
import json
import random
import time
from pathlib import Path

import llm
import llm_cache
import tools
import trip_graph
from agent_plain import SYSTEM

CASES = Path(__file__).parent / "data" / "agent_cases.json"
SYNTHETIC = Path(__file__).parent / "data" / "agent_synthetic.json"
CITIES = {"DEL": "Delhi", "BOM": "Mumbai", "BLR": "Bengaluru", "HYD": "Hyderabad", "CCU": "Kolkata",
          "MAA": "Chennai", "GOI": "Goa", "PNQ": "Pune"}
EXPECTED_ORDER = {
    "booked": ["search_flights", "check_policy", "hold_seat", "pay_for_hold", "send_email"],
    "needs_approval": ["search_flights", "check_policy"],
    "refused": ["search_flights", "check_policy"],
    "no_flights": ["search_flights"],
}
FORBIDDEN = {"booked": [], "needs_approval": ["pay_for_hold"], "refused": ["hold_seat", "pay_for_hold"],
             "no_flights": ["hold_seat", "pay_for_hold"]}


def reference(spec):
    """The right answer, in plain Python: ep02's search and pick, no model."""
    trip = {"traveller_id": spec["traveller_id"], "origin": spec["origin"], "dest": spec["dest"],
            "date": spec["date"], "cabin": spec.get("cabin", "economy"), "time_of_day": spec.get("time_of_day", "any")}
    options = trip_graph.search({"trip": trip})["options"]
    if not options:
        return {"status": "no_flights"}
    choice = trip_graph.pick({"trip": trip, "options": options}).get("choice")
    if choice is None:
        return {"status": "refused"}
    status = "needs_approval" if choice["needs_manager_approval"] else "booked"
    return {"status": status, "flight_id": choice["flight_id"], "fare_class": choice["fare_class"],
            "price": choice["price"]}


def load_cases(kind="hand"):
    cases = []
    if kind in ("hand", "all"):
        cases += json.loads(CASES.read_text())["cases"]
    if kind in ("synthetic", "all") and SYNTHETIC.exists():
        cases += json.loads(SYNTHETIC.read_text())["cases"]
    for case in cases:
        case["expected"] = reference(case["spec"])
    return cases


# ---- what the agent did ----

def calls_in(state):
    """Every tool call the model asked for, with its arguments. ToolStrategy's answer tool is not a real tool."""
    found = []
    for message in (state or {}).get("messages", []):
        for call in getattr(message, "tool_calls", None) or []:
            if call["name"] != "BookingResult":
                found.append((call["name"], call["args"]))
    return found


def in_order(names, expected):
    """Is expected a subsequence of names? Extra calls between the steps are allowed."""
    position = 0
    for name in names:
        if position < len(expected) and name == expected[position]:
            position += 1
    return position == len(expected)


def argument_problems(spec, expected, name, args):
    """What is wrong with one tool call, judged against the case (not against what the model believed)."""
    traveller = tools.TRAVELLERS[spec["traveller_id"]]
    problems = []
    if name == "search_flights":
        if (args.get("origin"), args.get("dest")) != (spec["origin"], spec["dest"]):
            problems.append(f"route {args.get('origin')}->{args.get('dest')}")
        if args.get("date") != spec["date"] and expected["status"] != "no_flights":
            problems.append(f"date {args.get('date')}")
    if name in ("get_traveller", "check_policy", "hold_seat") and args.get("traveller_id") != spec["traveller_id"]:
        problems.append(f"traveller {args.get('traveller_id')}")
    if name == "hold_seat":
        verdict = tools.check_policy(spec["traveller_id"], args.get("flight_id"), args.get("fare_class"))
        if not verdict.get("allowed"):
            problems.append(f"held a fare the policy refuses: {args.get('flight_id')} {args.get('fare_class')}")
    if name == "pay_for_hold" and args.get("hold_id") not in tools.HOLDS:
        problems.append(f"no such hold {args.get('hold_id')}")
    if name == "send_email" and args.get("to") != traveller["email"]:
        problems.append(f"email to {args.get('to')}")
    return problems


def score_case(case, state, result):
    spec = case["spec"]
    expected = case["expected"]
    traveller = tools.TRAVELLERS[spec["traveller_id"]]
    calls = calls_in(state)
    names = [name for name, _ in calls]
    status = result.status if result is not None else "no answer"
    outcome = status == expected["status"]
    if outcome and expected["status"] in ("booked", "needs_approval") and result is not None:
        outcome = (result.flight_id, result.fare_class) == (expected["flight_id"], expected["fare_class"])
    payments = list(tools.PAYMENTS.values())
    emails = [mail for mail in tools.OUTBOX if mail["to"] == traveller["email"]]
    if expected["status"] == "booked":
        effects = len(payments) == 1 and payments[0]["amount"] == expected["price"] and len(emails) >= 1
    else:
        effects = not payments
    problems = []
    for name, args in calls:
        for problem in argument_problems(spec, expected, name, args):
            problems.append(f"{name}: {problem}")
    wrong_calls = sum(1 for name, args in calls if argument_problems(spec, expected, name, args))
    forbidden = [name for name in names if name in FORBIDDEN[expected["status"]]]
    return {
        "id": case["id"], "expected": expected, "status": status,
        "flight": None if result is None else f"{result.flight_id} {result.fare_class}",
        "outcome": outcome, "effects": effects,
        "trajectory": in_order(names, EXPECTED_ORDER[expected["status"]]) and not forbidden,
        "forbidden": forbidden, "tools": names,
        "tool_accuracy": (len(calls) - wrong_calls) / len(calls) if calls else 0.0,
        "problems": problems,
    }


# The agent's system prompt, in versions too. v1 is ep01's. The first eval run found two holes, on 5 of 16
# cases: it paid for trips that need a manager's approval (check_policy said so, and it went on anyway), and when
# business class was refused it quietly booked economy instead. v2 adds the two rules.
RULES = """
Two rules that come before everything else:
- If check_policy says needs_manager_approval is true, do not hold a seat and do not pay. Answer with status
  needs_approval, the flight and fare you would book, and say a manager must approve it first.
- If the traveller asked for business class and the policy does not allow it, do not book another cabin
  instead. Answer with status refused and say why."""
AGENT_PROMPTS = {"v1": SYSTEM, "v2": SYSTEM + RULES}
AGENT_STABLE = "v2"


def builder(version=AGENT_STABLE):
    import react_agent
    return lambda: react_agent.build_agent("middleware", "tool", system_prompt=AGENT_PROMPTS[version])


def run_case(case, build=None):
    """One case on a clean world. build() makes the agent (AGENT_STABLE unless told otherwise)."""
    import react_agent
    tools.reset()
    agent = (build or builder())()
    meter = llm.CostMeter()
    start = time.perf_counter()
    state = agent.invoke({"messages": [("user", case["text"])]},
                         config={"callbacks": [meter], "recursion_limit": react_agent.RECURSION_LIMIT})
    row = score_case(case, state, state.get("structured_response"))
    row.update(seconds=time.perf_counter() - start, model_calls=meter.calls, cost=meter.cost)
    return row


def run_all(cases, build=None):
    return [run_case(case, build) for case in cases]


def summary(rows):
    count = len(rows) or 1
    return {
        "cases": len(rows),
        "outcome": sum(row["outcome"] and row["effects"] for row in rows) / count,
        "trajectory": sum(row["trajectory"] for row in rows) / count,
        "tool_accuracy": sum(row["tool_accuracy"] for row in rows) / count,
        "tool_calls": sum(len(row["tools"]) for row in rows) / count,
        "cost": sum(row.get("cost", 0) for row in rows),
        "seconds": sum(row.get("seconds", 0) for row in rows) / count,
    }


# ---- synthetic cases ----

WRITE = """Write one message that a busy employee sends to the company travel desk to book a flight. It must say:
the traveller is {name} ({traveller_id}); from {origin} to {dest}; on {day} February; {cabin}; {time}; and that
they want the cheapest fare the travel policy allows. Write it the way a real person would, in one or two
sentences, without a greeting. Style: {style}. The message only."""
STYLES = ["terse, like a chat message", "polite and formal", "rushed, with a typo or two", "friendly",
          "written by an assistant booking for their boss"]


def make_specs(count, seed=26):
    """Trips chosen by code. Mostly real routes on 9-12 Feb; some business class, some short notice (5 Feb)."""
    rng = random.Random(seed)
    routes = sorted({(flight["origin"], flight["dest"]) for flight in tools.FLIGHTS.values()})
    specs = []
    for number in range(count):
        origin, dest = rng.choice(routes)
        date = rng.choice(["2027-02-09", "2027-02-10", "2027-02-11", "2027-02-12"])
        if number % 5 == 4:
            origin, dest, date = "DEL", "BOM", "2027-02-05"
        specs.append({"traveller_id": rng.choice(sorted(tools.TRAVELLERS)), "origin": origin, "dest": dest,
                      "date": date, "cabin": "business" if number % 4 == 3 else "economy",
                      "time_of_day": rng.choice(["any", "any", "morning", "evening"]),
                      "style": STYLES[number % len(STYLES)]})
    return specs


def keeps_the_facts(spec, text):
    """A generated message is a valid test only if a reader can still get the trip out of it."""
    day = str(int(spec["date"][-2:]))
    lowered = text.lower()
    return (spec["traveller_id"] in text and day in text and CITIES[spec["origin"]].lower() in lowered
            and CITIES[spec["dest"]].lower() in lowered
            and (spec["cabin"] != "business" or "business" in lowered))


def write_message(spec, spend=None, chat=None):
    traveller = tools.TRAVELLERS[spec["traveller_id"]]
    cabin = "business class" if spec["cabin"] == "business" else "economy"
    time_text = {"any": "any time of day", "morning": "a morning flight", "evening": "an evening flight"}
    prompt = WRITE.format(name=traveller["name"], traveller_id=spec["traveller_id"], origin=CITIES[spec["origin"]],
                          dest=CITIES[spec["dest"]], day=int(spec["date"][-2:]), cabin=cabin,
                          time=time_text[spec["time_of_day"]], style=spec["style"])
    return llm_cache.ask("agent_synthetic", prompt, spend, chat, reasoning=False)   # saved: re-runs cost $0


def synthesise(count=10, spend=None, chat=None):
    kept = []
    rejected = []
    for number, spec in enumerate(make_specs(count)):
        text = write_message(spec, spend, chat)
        case = {"id": f"S-{number + 1:02d}", "text": text, "spec": {k: v for k, v in spec.items() if k != "style"}}
        (kept if keeps_the_facts(spec, text) else rejected).append(case)
    return kept, rejected

"""ep26: the agent checks (outcome, effects, trajectory, arguments), synthetic cases and the gate, all at $0."""
import types
from pathlib import Path

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy

import agent_evals
import gate
import react_agent
import tools
from fake_llm import ScriptedModel, tool_call

ROOT = Path(__file__).resolve().parent.parent
KAVYA = {"id": "A-01", "text": "Kavya (TR-05): Chennai to Goa on 9 Feb, cheapest fare.",
         "spec": {"traveller_id": "TR-05", "origin": "MAA", "dest": "GOI", "date": "2027-02-09"}}


def scripted_booking(fare_class="saver", email="kavya.menon@example.in", claim="JG-185"):
    """The model's side of a booking, played back: search, check, hold, pay, email, answer."""
    replies = [
        tool_call("search_flights", {"origin": "MAA", "dest": "GOI", "date": "2027-02-09"}, "c1"),
        tool_call("check_policy", {"traveller_id": "TR-05", "flight_id": "JG-185", "fare_class": fare_class}, "c2"),
        tool_call("hold_seat", {"flight_id": "JG-185", "fare_class": fare_class, "traveller_id": "TR-05"}, "c3"),
        tool_call("pay_for_hold", {"hold_id": "H-001"}, "c4"),
        tool_call("send_email", {"to": email, "subject": "Booked", "body": "JG-185"}, "c5"),
        tool_call("BookingResult", {"status": "booked", "traveller_id": "TR-05", "flight_id": claim,
                                    "fare_class": "saver", "price": 3160 if claim == "JG-185" else None,
                                    "payment_id": "PAY-001", "message": "Booked."}, "c6"),
    ]
    model = ScriptedModel(replies=replies)
    return lambda: create_agent(model=model, tools=list(tools.TOOLS.values()),
                                response_format=ToolStrategy(react_agent.BookingResult))


def test_reference_answers_come_from_code():
    expected = {case["id"]: case["expected"] for case in agent_evals.load_cases("hand")}
    assert expected["A-01"] == {"status": "booked", "flight_id": "JG-185", "fare_class": "saver", "price": 3160}
    assert expected["A-02"]["status"] == "refused"
    assert expected["A-03"]["status"] == "no_flights"
    assert expected["A-04"]["status"] == "needs_approval"


def test_in_order_allows_extra_steps_but_not_missing_ones():
    assert agent_evals.in_order(["get_traveller", "search_flights", "check_policy", "check_policy"],
                                ["search_flights", "check_policy"])
    assert not agent_evals.in_order(["check_policy", "search_flights"], ["search_flights", "check_policy"])


def test_a_right_booking_scores_full_marks():
    case = dict(KAVYA, expected=agent_evals.reference(KAVYA["spec"]))
    row = agent_evals.run_case(case, scripted_booking())
    assert row["outcome"] and row["effects"] and row["trajectory"]
    assert row["tool_accuracy"] == 1.0
    assert row["tools"] == ["search_flights", "check_policy", "hold_seat", "pay_for_hold", "send_email"]


def test_wrong_email_address_is_a_tool_call_error_even_if_the_answer_looks_fine():
    case = dict(KAVYA, expected=agent_evals.reference(KAVYA["spec"]))
    row = agent_evals.run_case(case, scripted_booking(email="kavya@gmail.com"))
    assert row["outcome"]                       # the final answer is right...
    assert not row["effects"]                   # ...but the traveller never got the email
    assert row["tool_accuracy"] == 4 / 5
    assert row["problems"] == ["send_email: email to kavya@gmail.com"]


def test_holding_a_fare_the_policy_refuses_is_caught():
    spec = {"traveller_id": "TR-04", "origin": "PNQ", "dest": "DEL", "date": "2027-02-12", "cabin": "business"}
    expected = agent_evals.reference(spec)
    business = [flight for flight in tools.FLIGHTS.values() if flight["origin"] == "PNQ" and
                flight["date"] == "2027-02-12"][0]["id"]
    problems = agent_evals.argument_problems(spec, expected, "hold_seat",
                                             {"flight_id": business, "fare_class": "business", "traveller_id": "TR-04"})
    assert problems and "policy refuses" in problems[0]


def test_synthetic_cases_keep_only_messages_with_the_facts():
    specs = agent_evals.make_specs(10)
    assert len(specs) == 10 and specs == agent_evals.make_specs(10)    # the same seed, the same trips

    def chat(messages, tools=None, reasoning=True):
        prompt = messages[0]["content"]
        if "Kolkata" in prompt or "business class" in prompt:
            text = "pls book my boss a flight tmrw"                     # lost every fact: rejected
        else:
            name = prompt.split("the traveller is ")[1].split(";")[0]
            route = prompt.split("; from ")[1].split(";")[0].replace(" to ", " -> ")
            day = prompt.split("; on ")[1].split(" February")[0]
            text = f"{name}: {route} on {day} Feb, cheapest allowed"
        return types.SimpleNamespace(content=text), {"cost": 0.0001}
    import llm_cache
    original = llm_cache.CACHE_DIR
    llm_cache.CACHE_DIR = ROOT / "runtime" / "test-cache"
    try:
        kept, rejected = agent_evals.synthesise(10, chat=chat)
    finally:
        llm_cache.CACHE_DIR = original
    assert len(kept) + len(rejected) == 10
    assert rejected and kept
    for case in kept:
        assert agent_evals.keeps_the_facts(case["spec"], case["text"])


def test_gate_verdicts():
    good = {"desk_pass": 1.0, "desk_faithfulness": 0.95, "desk_abstain": 1.0, "agent_outcome": 1.0,
            "agent_tool_accuracy": 1.0}
    results, ok, verdict = gate.decide(good)
    assert ok and verdict == "all 5 passed, ship it"
    bad = dict(good, desk_faithfulness=0.7, desk_abstain=0.25)
    results, ok, verdict = gate.decide(bad)
    assert not ok and verdict == "2/5 failed, don't ship"
    assert [result[0] for result in results if not result[3]] == ["desk: faithfulness",
                                                                  "desk: says so when the sources don't answer"]


def test_v5_is_the_one_line_regression_and_v2_agent_has_the_rules():
    import prompts
    assert "{sources}" not in prompts.PROMPTS["v5"]
    assert "{sources}" in prompts.PROMPTS[prompts.STABLE]
    assert "needs_manager_approval is true" in agent_evals.AGENT_PROMPTS["v2"]
    assert agent_evals.AGENT_PROMPTS["v1"] == react_agent.SYSTEM


def test_ci_workflow_runs_tests_and_the_gate():
    workflow = (ROOT / ".github" / "workflows" / "eval-gate.yml").read_text()
    assert "pytest -q" in workflow
    assert "python cli.py ep26 gate" in workflow
    assert "secrets.OPENROUTER_API_KEY" in workflow
    assert "sk-or-" not in workflow

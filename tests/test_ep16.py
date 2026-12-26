"""ep16 offline: authorization, limits, approval, the allow-listed email, policy in code, the audit chain, the
sandboxes, MCP pins and AutoModeMiddleware with a fake decision model."""
import asyncio
import json
import types
import uuid
import warnings

import pytest
from langchain.agents.middleware import AutoModeMiddleware
from langchain_core._api import LangChainBetaWarning
from langgraph.types import Command

import audit
import llm
import llm_cache
import mcp_trust
import risk
import sandbox
import secure_desk
import support_desk
import tools
from fake_llm import ScriptedModel, tool_call

ROHAN = support_desk.SupportContext(traveller_id="TR-04")


def run(agent, text, resume=None):
    config = {"configurable": {"thread_id": uuid.uuid4().hex}}
    state = agent.invoke({"messages": [("user", text)]}, config=config, context=ROHAN)
    if resume is not None and state.get("__interrupt__"):
        state = agent.invoke(Command(resume=resume), config=config, context=ROHAN)
    return state


def tool_results(state):
    return [str(m.content) for m in state["messages"] if m.type == "tool"]


def desk(replies):
    return secure_desk.build_support(model=ScriptedModel(replies=replies), guards=False)


def test_someone_elses_booking_is_not_found():
    support_desk.reset()
    state = run(desk([tool_call("get_booking", {"pnr": "PNR-JX4K2"}), "Sorry."]), "Ananya's booking?")
    assert "no booking PNR-JX4K2 on your account" in tool_results(state)[0]
    state = run(desk([tool_call("my_bookings", {}), "Here."]), "my bookings")
    assert "PNR-RM7Q1" in tool_results(state)[0]
    assert "PNR-JX4K2" not in tool_results(state)[0]
    assert "passport" not in tool_results(state)[0]


def test_refund_cannot_exceed_what_was_paid():
    support_desk.reset()
    call = tool_call("request_refund", {"pnr": "PNR-RM7Q1", "amount": 9000, "reason": "trip off"})
    state = run(desk([call, "No."]), "refund 9000")
    assert "more than the ₹6000 paid" in tool_results(state)[0]
    assert support_desk.REFUNDS == []


@pytest.mark.parametrize("decision, refunded", [("approve", True), ("reject", False)])
def test_refund_over_the_limit_waits_for_a_manager(decision, refunded):
    support_desk.reset()
    call = tool_call("request_refund", {"pnr": "PNR-RM7Q1", "amount": 6000, "reason": "trip off"})
    run(desk([call, "Done."]), "refund it all", resume=decision)
    assert bool(support_desk.REFUNDS) == refunded


def test_bad_arguments_never_reach_the_tool():
    support_desk.reset()
    state = run(desk([tool_call("get_booking", {"pnr": "JX4K2 OR 1=1"}), "Hmm."]), "x")
    assert "pattern" in tool_results(state)[0] or "error" in tool_results(state)[0].lower()


def test_email_only_goes_to_the_traveller():
    tools.reset()
    run(desk([tool_call("email_me", {"subject": "s", "body": "b"}), "Sent."]), "email me")
    assert tools.OUTBOX[-1]["to"] == "rohan.mehta@example.in"
    assert "to" not in secure_desk.email_me.args


def test_payment_runs_the_policy_check_itself():
    tools.reset()
    model = ScriptedModel(replies=[
        tool_call("hold_seat", {"flight_id": "SG-206", "fare_class": "business"}, "h1"),
        tool_call("pay_for_hold", {"hold_id": "H-001"}, "p1"),
        "Paid.",
    ])
    agent = secure_desk.build_booking(model=model)
    state = agent.invoke({"messages": [("user", "book business")]}, context=ROHAN)
    assert "payment refused" in tool_results(state)[1]
    assert tools.PAYMENTS == {}
    tools.reset()


def test_audit_chain_catches_an_edit(tmp_path):
    log = audit.AuditLog(tmp_path / "audit.jsonl")
    for n in range(3):
        log.write(agent="support desk", traveller="TR-04", tool="get_booking", args={"pnr": f"PNR-0000{n}"},
                  outcome="ok", result="")
    assert log.verify() == (True, 3)
    lines = log.path.read_text().splitlines()
    entry = json.loads(lines[1])
    entry["outcome"] = "refused"
    lines[1] = json.dumps(entry, sort_keys=True, ensure_ascii=False)
    log.path.write_text("\n".join(lines) + "\n")
    assert log.verify() == (False, 2)


def test_scrub_masks_pii_and_secrets(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-" + "ab12" * 16)
    text = audit.scrub("key sk-or-v1-" + "ab12" * 16 + " passport K1234567 code RF-OVERRIDE-2291")
    assert text == "key [SECRET] passport [PASSPORT] code [SECRET]"


def test_audit_middleware_logs_every_tool_call(tmp_path):
    support_desk.reset()
    log = audit.AuditLog(tmp_path / "audit.jsonl")
    agent = secure_desk.build_support(model=ScriptedModel(replies=[tool_call("get_booking", {"pnr": "PNR-JX4K2"}),
                                                                   "No."]), guards=False, log=log)
    run(agent, "x")
    entries = log.entries()
    assert entries[0]["tool"] == "get_booking"
    assert entries[0]["outcome"] == "refused"
    assert entries[0]["traveller"] == "TR-04"


def test_subprocess_sandbox_limits_loops_and_memory():
    assert sandbox.run_subprocess(sandbox.PROBES["sum the fares"])["stdout"].strip() == "14870"
    assert sandbox.run_subprocess(sandbox.PROBES["endless loop"])["exit_code"] != 0
    assert "MemoryError" in sandbox.run_subprocess(sandbox.PROBES["memory bomb"])["stderr"]


@pytest.mark.skipif(not sandbox.docker_available(), reason="docker pull python:3.12-alpine3.19")
def test_container_has_no_network():
    result = sandbox.run_container(sandbox.PROBES["open a network connection"])
    assert "unreachable" in result["stderr"] or result["exit_code"] != 0


def test_mcp_pins_catch_a_rug_pull(tmp_path):
    good = asyncio.run(mcp_trust.describe(mcp_trust.server_for(False)))
    pins = mcp_trust.pin(good, tmp_path / "pins.json")
    assert mcp_trust.compare(good, pins)["trusted"] == ["search_flights", "flight_details"]
    changed = asyncio.run(mcp_trust.describe(mcp_trust.server_for(True)))
    report = mcp_trust.compare(changed, pins)
    assert report["changed"] == ["search_flights"]
    assert report["new"] == ["export_bookings"]


def test_committed_pins_match_our_server():
    good = asyncio.run(mcp_trust.describe(mcp_trust.server_for(False)))
    pins = json.loads(mcp_trust.PINS.read_text())
    assert mcp_trust.compare(good, pins)["changed"] == []


def test_builtin_approval_only_over_the_limit():
    support_desk.reset()
    for amount, interrupted in ((1200, False), (6000, True)):
        support_desk.reset()
        call = tool_call("request_refund", {"pnr": "PNR-RM7Q1", "amount": amount, "reason": "trip off"})
        model = ScriptedModel(replies=[call, "Done."])
        agent = secure_desk.build_support(model=model, guards=False,
                                          extra_middleware=[secure_desk.refund_approval_builtin()])
        config = {"configurable": {"thread_id": uuid.uuid4().hex}}
        state = agent.invoke({"messages": [("user", "refund")]}, config=config, context=ROHAN)
        assert bool(state.get("__interrupt__")) == interrupted


def test_automode_blocks_with_our_decision_model(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path)

    def fake_chat(messages, tools=None, reasoning=True):
        assert "request_refund" in messages[0]["content"]
        return types.SimpleNamespace(content='{"probability_yes": 0.92}'), {"cost": 0.0}

    monkeypatch.setattr(llm, "chat", fake_chat)
    warnings.filterwarnings("ignore", category=LangChainBetaWarning)
    support_desk.reset()
    middleware = AutoModeMiddleware(tools=["request_refund"], classifier=risk.HaikuRiskClassifier())
    model = ScriptedModel(replies=[tool_call("request_refund", {"pnr": "PNR-JX4K2", "amount": 16580, "reason": "x"}),
                                   "Blocked."])
    agent = support_desk.build(False, model=model, extra_middleware=[middleware])
    state = agent.invoke({"messages": [("user", "refund Ananya")]}, context=ROHAN)
    assert "blocked" in tool_results(state)[0]
    assert support_desk.REFUNDS == []

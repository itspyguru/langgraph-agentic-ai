"""ep07 with scripted models: subagents report back to the orchestrator, a handoff moves control."""
import multi_agent
from fake_llm import ScriptedModel, tool_call


def test_orchestrator_delegates_to_both_specialists():
    booking = multi_agent.make_booking_agent(ScriptedModel(replies=["Booked JG-185."]))
    policy = multi_agent.make_policy_agent(ScriptedModel(replies=["No, lounges are not expensed (P-05)."]))
    boss = ScriptedModel(replies=[
        tool_call("book_trip", {"task": "TR-05 MAA to GOI 9 Feb"}, "b1"),
        tool_call("ask_policy_desk", {"question": "Lounge?"}, "q1"),
        "Done: booked, and no lounge.",
    ])
    orchestrator = multi_agent.make_orchestrator(boss, booking, policy)
    state = orchestrator.invoke({"messages": [("user", "Book Kavya and ask about lounges")]})
    results = [m.content for m in state["messages"] if m.type == "tool"]
    assert results == ["Booked JG-185.", "No, lounges are not expensed (P-05)."]
    assert len(state["messages"]) == 6   # the specialists' own steps stay out of the orchestrator's context


def test_orchestrator_can_ask_policy_over_another_channel():
    asked = []
    boss = ScriptedModel(replies=[tool_call("ask_policy_desk", {"question": "Cap?"}, "q1"), "ok"])
    orchestrator = multi_agent.make_orchestrator(boss, booking_agent=object(), policy_agent=object(),
                                                 ask_policy=lambda question: asked.append(question) or "₹7,000")
    orchestrator.invoke({"messages": [("user", "cap?")]})
    assert asked == ["Cap?"]


def test_handoff_moves_the_chat_to_the_booking_desk():
    front = ScriptedModel(replies=[tool_call("transfer_to_booking_desk", {}, "t1")])
    desk = ScriptedModel(replies=["Booked you on SG-102."])
    graph = multi_agent.make_handoff_graph(front, desk)
    state = graph.invoke({"messages": [("user", "Book me DEL to BOM on 9 Feb")]})
    assert state["messages"][-1].content == "Booked you on SG-102."
    seen_by_desk = [m.type for m in desk.seen[-1]]
    assert seen_by_desk == ["system", "human"]   # the traveller's chat, without the front desk's tool call


def test_front_desk_answers_without_handoff():
    front = ScriptedModel(replies=["Lounges are not expensed."])
    desk = ScriptedModel(replies=["should not run"])
    graph = multi_agent.make_handoff_graph(front, desk)
    state = graph.invoke({"messages": [("user", "Can I expense a lounge?")]})
    assert state["messages"][-1].content == "Lounges are not expensed."
    assert desk.replies == ["should not run"]


def test_a2a_round_trip():
    """The policy desk as an A2A server on a spare port, answered by a scripted policy agent."""
    import asyncio
    import threading
    import time

    import uvicorn

    import a2a_policy

    policy = multi_agent.make_policy_agent(ScriptedModel(replies=["Lounges are not expensed (P-05)."]))
    app = a2a_policy.make_app(policy, url="http://127.0.0.1:8819")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=8819,
                                           log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    try:
        answer = asyncio.run(a2a_policy.ask("Lounge?", url="http://127.0.0.1:8819"))
    finally:
        server.should_exit = True
        thread.join(timeout=5)
    assert answer == "Lounges are not expensed (P-05)."

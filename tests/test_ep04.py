"""ep04: compaction logic offline. Threads and the store against the real Postgres (skipped if it is down)."""
import uuid

import psycopg
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

import llm
import memory
from fake_llm import ScriptedModel, tool_call


def postgres_is_up():
    try:
        psycopg.connect(memory.DB_URL, connect_timeout=2).close()
        return True
    except psycopg.OperationalError:
        return False


needs_postgres = pytest.mark.skipif(not postgres_is_up(), reason="docker compose up -d postgres")


def test_recent_start_never_cuts_a_tool_call_from_its_result():
    messages = [
        HumanMessage(content="q1"), AIMessage(content="a1"),
        HumanMessage(content="q2"), tool_call("search_flights", {}, "c1"),
        ToolMessage(content="{}", tool_call_id="c1"), AIMessage(content="a2"),
        HumanMessage(content="q3"), AIMessage(content="a3"),
    ]
    start = memory.recent_start(messages, keep=5)
    assert isinstance(messages[start], HumanMessage)
    assert start == 2


@needs_postgres
def test_thread_remembers_and_store_crosses_threads(monkeypatch):
    monkeypatch.setattr(memory.llm, "make_model", lambda: ScriptedModel(replies=["summary"]))
    fake = ScriptedModel(replies=[
        tool_call("remember_preference", {"preference": "aisle seat"}, "p1"),
        "Saved.",
        "Hello again.",
        "New thread.",
    ])
    traveller = f"TR-T{uuid.uuid4().hex[:6]}"
    meter = llm.CostMeter()
    with memory.postgres_memory() as (checkpointer, store):
        agent = memory.build_agent(checkpointer, store, "none", model=fake)
        thread = f"test-{uuid.uuid4().hex[:8]}"
        memory.say(agent, thread, traveller, "Remember: aisle seat", meter)
        reply, size = memory.say(agent, thread, traveller, "hi again", meter)
        assert size == 6   # user, tool call, tool result, reply, user, reply: the first turn came back
        reply, size = memory.say(agent, f"{thread}-b", traveller, "new chat", meter)
        assert size == 2   # a new thread starts empty...
        assert memory.saved_preferences(store, traveller) == ["aisle seat"]   # ...but the store remembers
        system_prompt = fake.seen[-1][0].content
        assert "aisle seat" in system_prompt


@needs_postgres
def test_hand_compaction_shrinks_a_long_thread(monkeypatch):
    monkeypatch.setattr(memory.llm, "make_model", lambda: ScriptedModel(replies=["short summary"]))
    fake = ScriptedModel(replies=[f"answer {n}" for n in range(12)])
    meter = llm.CostMeter()
    with memory.postgres_memory() as (checkpointer, store):
        agent = memory.build_agent(checkpointer, store, "hand", model=fake)
        thread = f"test-{uuid.uuid4().hex[:8]}"
        sizes = []
        for n in range(10):
            reply, size = memory.say(agent, thread, "TR-02", f"question {n}", meter)
            sizes.append(size)
    assert max(sizes) <= memory.COMPACT_AFTER + 2
    assert sizes[-1] < sizes[-3] or sizes[-2] < sizes[-4]

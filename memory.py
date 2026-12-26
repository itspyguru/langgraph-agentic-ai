"""ep04: memory and context engineering.

1. Short-term memory: a checkpointer saves the whole chat after every step, per thread (one thread = one conversation).
   PostgresSaver keeps it in Postgres, so it survives a restart.
2. Long-term memory: a store keeps facts across threads (the traveller's preferences), in Postgres too.
3. Context compaction: when the chat grows, old messages are replaced by a short summary.
   First by hand (a before_model middleware), then the built-in SummarizationMiddleware."""
import os
import uuid
from contextlib import contextmanager
from dataclasses import dataclass

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import ModelRequest, SummarizationMiddleware, before_model, dynamic_prompt
from langchain.tools import ToolRuntime
from langchain_core.messages import HumanMessage, RemoveMessage, SystemMessage
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.store.postgres import PostgresStore

import llm
import tools
from agent_plain import SYSTEM

DB_URL = os.getenv("DATABASE_URL", "postgresql://yatra:yatra@localhost:5433/yatradesk")
COMPACT_AFTER = 14   # messages in the chat before we compact
KEEP_RECENT = 6      # messages we always keep word for word


@dataclass
class TravelContext:
    """Who we are helping. Passed in with context=..., not part of the chat."""

    traveller_id: str


@contextmanager
def postgres_memory():
    """Open the checkpointer (short-term) and the store (long-term), both in Postgres."""
    with PostgresSaver.from_conn_string(DB_URL) as checkpointer, PostgresStore.from_conn_string(DB_URL) as store:
        checkpointer.setup()   # creates the tables the first time, does nothing after that
        store.setup()
        yield checkpointer, store


def remember_preference(preference: str, runtime: ToolRuntime[TravelContext]) -> str:
    """Save something the traveller wants us to remember for every future trip
    (seat, meal, airlines to avoid, times they like)."""
    namespace = ("preferences", runtime.context.traveller_id)
    runtime.store.put(namespace, uuid.uuid4().hex[:8], {"text": preference})
    return f"Saved for next time: {preference}"


def saved_preferences(store, traveller_id):
    items = store.search(("preferences", traveller_id))
    return [item.value["text"] for item in items]


@dynamic_prompt
def prompt_with_preferences(request: ModelRequest) -> str:
    """Before every model call, put the traveller's saved preferences into the system prompt."""
    traveller_id = request.runtime.context.traveller_id
    preferences = saved_preferences(request.runtime.store, traveller_id)
    lines = "\n".join(f"- {text}" for text in preferences) or "- none yet"
    return f"{SYSTEM}\n\nYou are helping traveller {traveller_id}. Their saved preferences:\n{lines}"


def recent_start(messages, keep):
    """Where the part we keep starts: the last `keep` messages, moved back to a user message,
    so a tool call is never cut off from its result."""
    start = max(len(messages) - keep, 0)
    while start > 0 and not isinstance(messages[start], HumanMessage):
        start -= 1
    return start


SUMMARY_PROMPT = "Summarise the travel-desk chat above in under 120 words. Keep every id, date, price and decision."


@before_model
def compact_history(state: AgentState, runtime):
    """Our own compaction: when the chat is too long, summarise the old part and keep the recent part."""
    messages = state["messages"]
    if len(messages) <= COMPACT_AFTER:
        return None
    start = recent_start(messages, KEEP_RECENT)
    if start == 0:
        return None
    old = messages[:start]
    summary = llm.make_model().invoke([SystemMessage(content=SYSTEM), *old, HumanMessage(content=SUMMARY_PROMPT)])
    print(f"   [compacted {len(old)} old messages into a summary]")
    return {
        "messages": [
            RemoveMessage(id=REMOVE_ALL_MESSAGES),   # wipe the saved chat...
            HumanMessage(content=f"Summary of our chat so far: {summary.content}"),
            *messages[start:],                       # ...and put back the summary plus the recent part
        ],
    }


def compaction(kind):
    if kind == "hand":
        return [compact_history]
    if kind == "middleware":
        return [SummarizationMiddleware(
            model=llm.make_model(),
            trigger=("messages", COMPACT_AFTER),
            keep=("messages", KEEP_RECENT),
        )]
    return []


def build_agent(checkpointer, store, compaction_kind="none", model=None):
    return create_agent(
        model=model or llm.make_model(),
        tools=list(tools.TOOLS.values()) + [remember_preference],
        middleware=[prompt_with_preferences] + compaction(compaction_kind),
        context_schema=TravelContext,
        checkpointer=checkpointer,
        store=store,
    )


def say(agent, thread_id, traveller_id, text, meter):
    """One user turn in one thread. The checkpointer brings back everything said before in that thread."""
    config = {"configurable": {"thread_id": thread_id}, "callbacks": [meter], "recursion_limit": 100}
    state = agent.invoke(
        {"messages": [("user", text)]},
        config=config,
        context=TravelContext(traveller_id=traveller_id),
    )
    return state["messages"][-1].content, len(state["messages"])

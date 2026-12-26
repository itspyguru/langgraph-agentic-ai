"""ep07: more than one agent.

1. Orchestrator-worker with subagents: the orchestrator splits a request into jobs and gives each job to a
   specialist by calling it like a tool. The specialist works in its own fresh context and only its final
   report comes back. (LangChain's v1 "subagents" pattern, the replacement for langgraph-supervisor.)
2. Handoffs: the front desk passes the whole conversation, and control, to the booking desk with
   Command(goto=..., graph=Command.PARENT). The booking desk answers the traveller directly.
3. A2A (a2a_policy.py): the policy specialist runs as its own service, and we call it over the A2A protocol."""
from langchain.agents import create_agent
from langchain.agents.middleware import ToolCallLimitMiddleware
from langchain.tools import ToolRuntime, tool
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command

import llm
import tools
from agent_plain import SYSTEM


def read_policies() -> list[dict]:
    """The whole company travel policy: every rule with its id (P-01 ...)."""
    return list(tools.POLICIES.values())


def make_booking_agent(model=None):
    return create_agent(
        model=model or llm.make_model(),
        tools=list(tools.TOOLS.values()),
        system_prompt=SYSTEM + "\nYou book exactly one trip. End with one short report: booked or not, and why.",
        name="booking_agent",
    )


MAX_POLICY_SEARCHES = 3


def make_policy_agent(model=None, search_tool=None):
    """ep08: the policy desk searches the whole policy library (rag.py) instead of reading five fixed rules.
    ep11: retrieval is a tool, so the agent decides when to search again, at most three times per question."""
    if search_tool is None:
        import rag
        search_tool = rag.search_policies_tool()
    return create_agent(
        model=model or llm.make_model(),
        tools=[search_tool],
        system_prompt="You answer questions about company travel policy, airline rules and visas. Search the "
                      "policy library first, answer only from what it returns, cite section ids in square "
                      "brackets like [co-travel-policy#p-05-meals-seats-and-lounges], and answer in at most "
                      "three sentences. If the results do not answer the question, search again with other "
                      "words.",
        middleware=[ToolCallLimitMiddleware(tool_name="search_policies", run_limit=MAX_POLICY_SEARCHES)],
        name="policy_agent",
    )


def last_text(state):
    return state["messages"][-1].content


def make_orchestrator(model=None, booking_agent=None, policy_agent=None, ask_policy=None):
    """ask_policy: how policy questions are answered. Default: the local policy agent. ep07's A2A version
    passes a function that asks the policy desk service over the network instead."""
    if booking_agent is None:
        booking_agent = make_booking_agent()
    if policy_agent is None:
        policy_agent = make_policy_agent()

    @tool
    def book_trip(task: str) -> str:
        """Give the booking specialist ONE trip: who (traveller id), from, to, date and any wishes.
        It searches, checks the policy, holds, pays and emails, then reports back."""
        return last_text(booking_agent.invoke({"messages": [("user", task)]}))

    @tool
    def ask_policy_desk(question: str) -> str:
        """Ask the policy specialist a question about the company travel policy."""
        if ask_policy is not None:
            return ask_policy(question)
        return last_text(policy_agent.invoke({"messages": [("user", question)]}))

    return create_agent(
        model=model or llm.make_model(),
        tools=[book_trip, ask_policy_desk],
        system_prompt="You are YatraDesk's coordinator. Split the request into jobs: one book_trip per trip, "
                      "ask_policy_desk for policy questions. Do not book or answer policy yourself. "
                      "Finish with one short summary of every job.",
        name="orchestrator",
    )


def visible_chat(messages):
    """What the traveller actually saw: their messages and our plain replies, not the front desk's tool calls.
    (Handing over the tool calls too confused the booking desk: it took them for its own, ep07.)"""
    chat = []
    for message in messages:
        if message.type == "human" or (message.type == "ai" and not message.tool_calls):
            chat.append(message)
    return chat


@tool
def transfer_to_booking_desk(runtime: ToolRuntime) -> Command:
    """Hand the traveller over to the booking desk, when they want to book a flight."""
    return Command(
        goto="booking_desk",
        graph=Command.PARENT,                                    # jump in the outer graph, not inside this agent
        update={"messages": visible_chat(runtime.state["messages"])},   # the booking desk sees the chat
    )


def make_handoff_graph(front_model=None, booking_model=None):
    front_desk = create_agent(
        model=front_model or llm.make_model(),
        tools=[read_policies, transfer_to_booking_desk],
        system_prompt="You are YatraDesk's front desk. Answer general and policy questions yourself. "
                      "When the traveller wants a flight booked, call transfer_to_booking_desk.",
        name="front_desk",
    )
    booking_desk = make_booking_agent(booking_model)

    builder = StateGraph(MessagesState)
    builder.add_node("front_desk", front_desk, destinations=("booking_desk",))
    builder.add_node("booking_desk", booking_desk)
    builder.add_edge(START, "front_desk")
    builder.add_edge("booking_desk", END)
    return builder.compile()


def tool_calls_in(messages):
    calls = []
    for message in messages:
        for call in getattr(message, "tool_calls", None) or []:
            calls.append(call["name"])
    return calls

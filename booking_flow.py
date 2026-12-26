"""ep05: streaming + human in the loop.

The ep02 booking graph, with a person in the middle: we hold the seat, then interrupt() pauses the graph and
asks a human to approve, edit (another fare class) or reject before any money moves. The pause is saved by the
checkpointer, so the answer can come minutes later, from another process: Command(resume=...) carries it in.

The catch: on resume, the paused node runs again from its first line. hold_seat() runs before interrupt(),
so without an idempotency key the seat is held twice (build(idempotent=False) shows it)."""
from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

import ledger
import llm
import tools
import trip_graph
from agent_plain import SYSTEM
from trip_graph import TripState


class BookingState(TripState, total=False):
    decision: dict
    confirmation: str


def search(state: BookingState):
    writer = get_stream_writer()   # stream_mode="custom": our own progress messages
    trip = state["trip"]
    writer({"progress": f"searching {trip['origin']} -> {trip['dest']} on {trip['date']}"})
    update = trip_graph.search(state)
    writer({"progress": f"found {len(update['options'])} flights, checking fares against the policy"})
    return update


def after_pick(state: BookingState):
    choice = state.get("choice")
    if choice is None:
        return "nothing_allowed"
    if choice["needs_manager_approval"]:
        return "ask_manager"
    return "hold_and_ask"


def make_hold_and_ask(idempotent):
    def hold_and_ask(state: BookingState, config: RunnableConfig):
        booking = config["configurable"]["thread_id"]
        choice = state["choice"]
        key = None
        if idempotent:
            key = f"{booking}:hold:{choice['flight_id']}:{choice['fare_class']}"
        held = ledger.hold_seat(booking, choice["flight_id"], choice["fare_class"], state["trip"]["traveller_id"], key)
        print(f"   [hold_and_ask runs: {held['hold_id']}, repeated={held['repeated']}]")

        decision = interrupt({                 # pause here, until Command(resume=...) brings the answer
            "question": "Approve this booking?",
            "flight_id": choice["flight_id"],
            "fare_class": choice["fare_class"],
            "depart": choice["depart"],
            "price": choice["price"],
            "hold_id": held["hold_id"],
        })
        return {"hold": held, "decision": decision, "steps": [f"human: {decision['action']}"]}
    return hold_and_ask


def after_decision(state: BookingState):
    return state["decision"]["action"]   # "approve", "edit" or "reject"


def edit(state: BookingState):
    """The human picked another fare class: release the old hold, check the policy, and ask again."""
    ledger.release_hold(state["hold"]["hold_id"])
    choice = dict(state["choice"])
    choice["fare_class"] = state["decision"]["fare_class"]
    flight = tools.FLIGHTS[choice["flight_id"]]
    choice["price"] = flight["fares"][choice["fare_class"]]["price"]
    verdict = tools.check_policy(state["trip"]["traveller_id"], choice["flight_id"], choice["fare_class"])
    if not verdict["allowed"]:
        return {"reply": f"Not allowed: {', '.join(verdict['reasons'])}", "steps": ["edit: not allowed"]}
    return {"choice": choice, "steps": [f"edit: {choice['fare_class']} ₹{choice['price']}"]}


def after_edit(state: BookingState):
    if state.get("reply"):
        return "end"
    return "hold_and_ask"


def reject(state: BookingState):
    ledger.release_hold(state["hold"]["hold_id"])
    reason = state["decision"].get("reason", "no reason given")
    return {"reply": f"Booking rejected ({reason}). The hold was released, nothing was charged.",
            "steps": ["reject"]}


def pay(state: BookingState, config: RunnableConfig):
    booking = config["configurable"]["thread_id"]
    payment = ledger.pay_for_hold(state["hold"]["hold_id"], key=f"{booking}:pay")
    return {"payment": payment, "steps": [f"pay: {payment['payment_id']} ₹{payment['amount']}"]}


def email(state: BookingState, config: RunnableConfig):
    booking = config["configurable"]["thread_id"]
    traveller = tools.get_traveller(state["trip"]["traveller_id"])
    choice = state["choice"]
    body = f"You're booked on {choice['flight_id']} at {choice['depart']} on {state['trip']['date']}."
    ledger.send_email(traveller["email"], "Your YatraDesk booking", body, key=f"{booking}:email")
    return {"steps": ["email"]}


confirm_model = llm.make_model()


def confirm(state: BookingState):
    """The one reply a person reads, so we stream it token by token (stream_mode="messages")."""
    traveller = tools.get_traveller(state["trip"]["traveller_id"])
    facts = {"traveller": traveller["name"], "trip": state["trip"], "choice": state["choice"],
             "payment": state["payment"]}
    reply = confirm_model.invoke([
        ("system", "Write a warm two-sentence booking confirmation from YatraDesk. Use only these facts."),
        ("user", str(facts)),
    ])
    return {"reply": reply.content, "steps": ["confirm"]}


def build(checkpointer, idempotent=True):
    builder = StateGraph(BookingState)
    builder.add_node("parse", trip_graph.parse)
    builder.add_node("search", search)
    builder.add_node("pick", trip_graph.pick)
    builder.add_node("no_flights", trip_graph.no_flights)
    builder.add_node("nothing_allowed", trip_graph.nothing_allowed)
    builder.add_node("ask_manager", trip_graph.ask_manager)
    builder.add_node("hold_and_ask", make_hold_and_ask(idempotent))
    builder.add_node("edit", edit)
    builder.add_node("reject", reject)
    builder.add_node("pay", pay)
    builder.add_node("email", email)
    builder.add_node("confirm", confirm)

    builder.add_edge(START, "parse")
    builder.add_edge("parse", "search")
    builder.add_conditional_edges("search", trip_graph.after_search, ["pick", "no_flights"])
    builder.add_conditional_edges("pick", after_pick, ["hold_and_ask", "nothing_allowed", "ask_manager"])
    builder.add_conditional_edges("hold_and_ask", after_decision, {"approve": "pay", "edit": "edit",
                                                                   "reject": "reject"})
    builder.add_conditional_edges("edit", after_edit, {"hold_and_ask": "hold_and_ask", "end": END})
    builder.add_edge("pay", "email")
    builder.add_edge("email", "confirm")
    for last in ["confirm", "reject", "no_flights", "nothing_allowed", "ask_manager"]:
        builder.add_edge(last, END)
    return builder.compile(checkpointer=checkpointer)


def stream(graph, graph_input, thread_id, meter):
    """Run until the graph ends or pauses, printing as it goes. Returns the saved state."""
    config = {"configurable": {"thread_id": thread_id}, "callbacks": [meter]}
    modes = ["updates", "custom", "messages"]   # node updates, our progress messages, model tokens
    for chunk in graph.stream(graph_input, config, stream_mode=modes, version="v2"):
        if chunk["type"] == "custom":
            print(f"   ... {chunk['data']['progress']}")
        elif chunk["type"] == "messages":
            token, metadata = chunk["data"]
            if metadata["langgraph_node"] == "confirm":
                print(token.content, end="", flush=True)
        elif chunk["type"] == "updates":
            for node in chunk["data"]:
                if node == "__interrupt__":
                    print("   paused: waiting for a human")
                elif node == "confirm":
                    print()
                else:
                    print(f"   step: {node}")
    return graph.get_state(config)


def build_agent_with_approval(checkpointer, model=None):
    """The one-line version for a ReAct agent: pause before every pay_for_hold call."""
    return create_agent(
        model=model or llm.make_model(),
        tools=list(tools.TOOLS.values()),
        system_prompt=SYSTEM,
        middleware=[HumanInTheLoopMiddleware(interrupt_on={"pay_for_hold": True})],
        checkpointer=checkpointer,
    )

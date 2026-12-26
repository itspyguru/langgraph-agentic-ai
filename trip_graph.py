"""ep02: LangGraph core. A booking as a graph we wire by hand: state, nodes, edges and conditional routing.
Only one node talks to the model (parse). Every other node is plain Python, so the route is ours, not the model's."""
import operator
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

import llm
import tools


class TripRequest(BaseModel):
    """What the traveller asked for, pulled out of their message."""

    traveller_id: str = Field(description="like TR-01")
    origin: str = Field(description="airport code, like BLR")
    dest: str = Field(description="airport code, like DEL")
    date: str = Field(description="YYYY-MM-DD")
    cabin: Literal["economy", "business"] = "economy"
    time_of_day: Literal["morning", "afternoon", "evening", "any"] = "any"


class TripState(TypedDict, total=False):
    request: str                              # the message, as typed
    trip: dict                                # TripRequest as a dict
    options: list[dict]                       # flights found
    choice: dict                              # the flight and fare we picked
    hold: dict
    payment: dict
    reply: str
    steps: Annotated[list[str], operator.add]  # a reducer: each node's list is added on, not replaced


PARSE_PROMPT = f"""Today is {tools.now():%d %B %Y}. Airports: DEL Delhi, BOM Mumbai, BLR Bengaluru, HYD Hyderabad,
CCU Kolkata, MAA Chennai, GOI Goa, PNQ Pune. Pull the trip out of this message."""

# function_calling, not the default json_schema: when ep05 streams, json_schema replies come back without token usage
parser = llm.make_model().with_structured_output(TripRequest, method="function_calling")


def parse(state: TripState):
    trip = parser.invoke([("system", PARSE_PROMPT), ("user", state["request"])])
    return {"trip": trip.model_dump(), "steps": ["parse"]}


def search(state: TripState):
    trip = state["trip"]
    options = tools.search_flights(trip["origin"], trip["dest"], trip["date"])["flights"]
    return {"options": options, "steps": [f"search: {len(options)} flights"]}


def in_time_window(depart, time_of_day):
    hour = int(depart.split(":")[0])
    if time_of_day == "morning":
        return hour < 12
    if time_of_day == "afternoon":
        return 12 <= hour < 17
    if time_of_day == "evening":
        return hour >= 17
    return True


def pick(state: TripState):
    """The cheapest fare that has a seat, fits the time of day and passes the policy."""
    trip = state["trip"]
    if trip["cabin"] == "business":
        classes = ["business"]
    else:
        classes = ["saver", "flexi"]

    best = None
    for flight in state["options"]:
        if not in_time_window(flight["depart"], trip["time_of_day"]):
            continue
        for fare_class in classes:
            fare = flight["fares"][fare_class]
            if fare["seats"] == 0:
                continue
            verdict = tools.check_policy(trip["traveller_id"], flight["flight_id"], fare_class)
            if verdict["allowed"] and (best is None or fare["price"] < best["price"]):
                best = {
                    "flight_id": flight["flight_id"],
                    "fare_class": fare_class,
                    "depart": flight["depart"],
                    "price": fare["price"],
                    "needs_manager_approval": verdict["needs_manager_approval"],
                }
    if best is None:
        return {"steps": ["pick: nothing allowed"]}
    return {"choice": best, "steps": [f"pick: {best['flight_id']} {best['fare_class']} ₹{best['price']}"]}


def after_search(state: TripState):
    if state["options"]:
        return "pick"
    return "no_flights"


def after_pick(state: TripState):
    choice = state.get("choice")
    if choice is None:
        return "nothing_allowed"
    if choice["needs_manager_approval"]:
        return "ask_manager"
    return "hold"


def hold(state: TripState):
    choice = state["choice"]
    held = tools.hold_seat(choice["flight_id"], choice["fare_class"], state["trip"]["traveller_id"])
    return {"hold": held, "steps": [f"hold: {held.get('hold_id', held.get('error'))}"]}


def pay(state: TripState):
    payment = tools.pay_for_hold(state["hold"]["hold_id"])
    return {"payment": payment, "steps": [f"pay: {payment['payment_id']} ₹{payment['amount']}"]}


def email(state: TripState):
    traveller = tools.get_traveller(state["trip"]["traveller_id"])
    choice = state["choice"]
    body = f"You're booked on {choice['flight_id']} at {choice['depart']} on {state['trip']['date']}."
    tools.send_email(traveller["email"], "Your YatraDesk booking", body)
    reply = f"Booked {traveller['name']} on {choice['flight_id']} ({choice['fare_class']}, ₹{choice['price']})."
    return {"reply": reply, "steps": ["email"]}


def no_flights(state: TripState):
    trip = state["trip"]
    return {"reply": f"No flights from {trip['origin']} to {trip['dest']} on {trip['date']}.", "steps": ["no_flights"]}


def nothing_allowed(state: TripState):
    return {"reply": "Flights exist, but no fare with a seat passes the travel policy.", "steps": ["nothing_allowed"]}


def ask_manager(state: TripState):
    choice = state["choice"]
    reply = f"{choice['flight_id']} (₹{choice['price']}) is under 7 days away, so a manager must approve it (P-03)."
    return {"reply": reply, "steps": ["ask_manager"]}


builder = StateGraph(TripState)
builder.add_node("parse", parse)
builder.add_node("search", search)
builder.add_node("pick", pick)
builder.add_node("hold", hold)
builder.add_node("pay", pay)
builder.add_node("email", email)
builder.add_node("no_flights", no_flights)
builder.add_node("nothing_allowed", nothing_allowed)
builder.add_node("ask_manager", ask_manager)

builder.add_edge(START, "parse")
builder.add_edge("parse", "search")
builder.add_conditional_edges("search", after_search, ["pick", "no_flights"])
builder.add_conditional_edges("pick", after_pick, ["hold", "nothing_allowed", "ask_manager"])
builder.add_edge("hold", "pay")
builder.add_edge("pay", "email")
builder.add_edge("email", END)
builder.add_edge("no_flights", END)
builder.add_edge("nothing_allowed", END)
builder.add_edge("ask_manager", END)
graph = builder.compile()


def run(request):
    meter = llm.CostMeter()
    state = graph.invoke({"request": request, "steps": []}, config={"callbacks": [meter]})
    return state, meter

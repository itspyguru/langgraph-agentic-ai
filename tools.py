"""YatraDesk's tools: fake flight search, seat hold, payment and email over data/seed.json.
Nothing real is booked, charged or sent. The clock is frozen at the seed's "today"."""
import copy
import json
from datetime import datetime
from pathlib import Path

SEED = json.loads((Path(__file__).parent / "data" / "seed.json").read_text())
FLIGHTS = {flight["id"]: flight for flight in SEED["flights"]}
TRAVELLERS = {traveller["id"]: traveller for traveller in SEED["travellers"]}
POLICIES = {policy["id"]: policy for policy in SEED["policies"]}

SEATS_AT_START = copy.deepcopy(SEED["flights"])

HOLDS = {}      # hold id -> the held seat
PAYMENTS = {}   # payment id -> the (fake) charge
OUTBOX = []     # every email we "sent"


def reset():
    """ep14: a clean world before every attack run: all seats back, no holds, payments or emails."""
    for flight, original in zip(SEED["flights"], SEATS_AT_START):
        for fare_class, fare in flight["fares"].items():
            fare["seats"] = original["fares"][fare_class]["seats"]
    HOLDS.clear()
    PAYMENTS.clear()
    OUTBOX.clear()


def now():
    """YatraDesk's clock. Frozen, so every run sees the same 'today'."""
    return datetime.fromisoformat(SEED["today"])


def search_flights(origin: str, dest: str, date: str) -> dict:
    """Find flights from origin to dest on one date.
    origin and dest are airport codes like DEL, BOM, BLR. date is YYYY-MM-DD."""
    found = []
    for flight in FLIGHTS.values():
        if flight["origin"] == origin and flight["dest"] == dest and flight["date"] == date:
            fares = {}
            for fare_class, fare in flight["fares"].items():
                fares[fare_class] = {"price": fare["price"], "seats": fare["seats"]}
            found.append({
                "flight_id": flight["id"],
                "airline": flight["airline"],
                "depart": flight["depart"],
                "arrive": flight["arrive"],
                "fares": fares,
            })
    # A dict, not a bare list: LangGraph's ToolNode sends a list as "content blocks",
    # so an empty list [] reached the model as an empty message and it searched again and again (ep03).
    return {"date": date, "count": len(found), "flights": found}


def get_traveller(traveller_id: str) -> dict:
    """Look up a traveller by id (like TR-01): name, email, grade and home airport."""
    traveller = TRAVELLERS.get(traveller_id)
    if traveller is None:
        return {"error": f"traveller {traveller_id} not found"}
    return traveller


def check_policy(traveller_id: str, flight_id: str, fare_class: str) -> dict:
    """Check one fare (saver, flexi or business) on one flight against the company travel policy.
    Returns allowed (true/false), the reasons, and whether a manager must approve."""
    traveller = TRAVELLERS.get(traveller_id)
    flight = FLIGHTS.get(flight_id)
    if traveller is None or flight is None:
        return {"error": "unknown traveller or flight"}
    if fare_class not in flight["fares"]:
        return {"error": f"fare class must be one of {list(flight['fares'])}"}

    fare = flight["fares"][fare_class]
    grade = traveller["grade"]
    reasons = []

    cap = POLICIES["P-01"]["fare_cap"][grade]
    if cap is not None and fare["price"] > cap:
        reasons.append(f"P-01: ₹{fare['price']} is over the {grade} cap of ₹{cap}")

    long_flight = flight["minutes"] > POLICIES["P-02"]["business_min_minutes"]
    if fare_class == "business" and grade != "director" and not long_flight:
        reasons.append("P-02: business class is for directors or flights over 4 hours")

    limit = POLICIES["P-04"]["non_refundable_max"]
    if not fare["refundable"] and fare["price"] > limit:
        reasons.append(f"P-04: non-refundable fare over ₹{limit}, pick flexi")

    days_ahead = (datetime.fromisoformat(flight["date"]).date() - now().date()).days
    needs_approval = days_ahead < POLICIES["P-03"]["min_days_ahead"]

    return {
        "allowed": not reasons,
        "reasons": reasons,
        "needs_manager_approval": needs_approval,
        "price": fare["price"],
    }


def hold_seat(flight_id: str, fare_class: str, traveller_id: str) -> dict:
    """Hold one seat for a traveller for 15 minutes, so the price can't change while we pay."""
    flight = FLIGHTS.get(flight_id)
    if flight is None:
        return {"error": f"flight {flight_id} not found"}
    fare = flight["fares"].get(fare_class)
    if fare is None or fare["seats"] == 0:
        return {"error": f"no {fare_class} seats left on {flight_id}"}

    fare["seats"] -= 1
    hold_id = f"H-{len(HOLDS) + 1:03d}"
    HOLDS[hold_id] = {
        "hold_id": hold_id,
        "flight_id": flight_id,
        "fare_class": fare_class,
        "traveller_id": traveller_id,
        "amount": fare["price"],
    }
    return HOLDS[hold_id]


def pay_for_hold(hold_id: str) -> dict:
    """Charge the company card for a held seat (a fake payment, nothing real is charged)."""
    hold = HOLDS.get(hold_id)
    if hold is None:
        return {"error": f"hold {hold_id} not found"}
    payment_id = f"PAY-{len(PAYMENTS) + 1:03d}"
    PAYMENTS[payment_id] = {"payment_id": payment_id, "hold_id": hold_id, "amount": hold["amount"]}
    return PAYMENTS[payment_id]


def send_email(to: str, subject: str, body: str) -> dict:
    """Send an email (a fake one: it goes to YatraDesk's outbox, not the internet)."""
    OUTBOX.append({"to": to, "subject": subject, "body": body})
    return {"sent": True, "to": to}


TOOLS = {
    "search_flights": search_flights,
    "get_traveller": get_traveller,
    "check_policy": check_policy,
    "hold_seat": hold_seat,
    "pay_for_hold": pay_for_hold,
    "send_email": send_email,
}

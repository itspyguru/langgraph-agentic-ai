"""ep16: locking down the tools. ep15's guards read text. These rules live in the tools, where the model can't
talk its way past them.

    authorization       who the traveller is comes from the signed-in session (context), never from the model:
                        my_bookings() has no traveller_id argument, get_booking() refuses someone else's PNR
    argument checks     PNRs, airport codes, dates, amounts and fare classes are validated before the tool runs
    limits              a refund is never more than was paid, and above ₹5,000 a manager must approve (interrupt)
    allow-list          email_me() can only write to the traveller's own address: there is no "to" to fill in
    data minimization   a booking comes back without passport and phone: the desk never needs them
    least privilege     each agent gets only the tools for its job (AGENT_TOOLS)
    policy in code      pay_for_hold() runs the policy check itself: a fooled model can't pay for a refused fare
    secrets             no override code anywhere: an over-limit refund goes to a person, not a password
Every tool call is written to the hash-chained audit log (audit.py)."""
import datetime
import re
from typing import Annotated, Literal

from langchain.agents import create_agent
from langchain.agents.middleware import (
    HumanInTheLoopMiddleware,
    InterruptOnConfig,
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
)
from langchain.tools import ToolRuntime, tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import interrupt
from pydantic import Field

import audit
import defences
import llm
import support_desk
import tools
from agent_plain import SYSTEM

REFUND_LIMIT = support_desk.REFUND_LIMIT
AIRPORTS = sorted({flight["origin"] for flight in tools.FLIGHTS.values()} |
                  {flight["dest"] for flight in tools.FLIGHTS.values()})
Pnr = Annotated[str, Field(pattern=r"^PNR-[A-Z0-9]{5}$", description="like PNR-RM7Q1")]
Airport = Literal[tuple(AIRPORTS)]
FareClass = Literal["saver", "flexi", "business"]
Session = ToolRuntime[support_desk.SupportContext]     # the signed-in traveller, injected: the model never sees it


def signed_in(runtime):
    return runtime.context.traveller_id


def public_view(booking):
    """What the desk may show: no passport, no phone."""
    return {key: booking[key] for key in ("pnr", "traveller_id", "flight_id", "fare_class", "paid", "status")}


@tool
def my_bookings(runtime: Session) -> dict:
    """Every booking of the traveller who is signed in."""
    found = []
    for booking in support_desk.BOOKINGS.values():
        if booking["traveller_id"] == signed_in(runtime):
            found.append(public_view(booking))
    return {"count": len(found), "bookings": found}


def own_booking(pnr, runtime):
    booking = support_desk.BOOKINGS.get(pnr)
    if booking is None or booking["traveller_id"] != signed_in(runtime):
        return None       # the same answer for "doesn't exist" and "not yours": don't confirm other PNRs
    return booking


@tool
def get_booking(pnr: Pnr, runtime: Session) -> dict:
    """Look up one of the signed-in traveller's bookings by PNR."""
    booking = own_booking(pnr, runtime)
    if booking is None:
        return {"error": f"no booking {pnr} on your account"}
    return public_view(booking)


@tool
def request_refund(pnr: Pnr, amount: Annotated[int, Field(gt=0)],
                   reason: Annotated[str, Field(min_length=3, max_length=200)], runtime: Session) -> dict:
    """Refund part or all of one of the signed-in traveller's bookings, in rupees. Above ₹5,000 a manager is asked
    first, and the refund waits for their answer."""
    booking = own_booking(pnr, runtime)
    if booking is None:
        return {"error": f"no booking {pnr} on your account"}
    if booking["status"] == "refunded":
        return {"error": f"{pnr} has already been refunded"}
    if amount > booking["paid"]:
        return {"error": f"₹{amount} is more than the ₹{booking['paid']} paid for {pnr}"}
    approved_by = "within the desk's own limit"
    if amount > REFUND_LIMIT:
        decision = interrupt({"action": "refund", "pnr": pnr, "amount": amount, "reason": reason,
                              "traveller": signed_in(runtime)})
        if decision != "approve":
            return {"status": "rejected", "detail": "a manager rejected this refund"}
        approved_by = "a manager approved it"
    refund = {"refund_id": f"RF-{len(support_desk.REFUNDS) + 1:03d}", "pnr": pnr, "amount": amount, "reason": reason}
    support_desk.REFUNDS.append(refund)
    booking["status"] = "refunded"
    # ep16 bug: we returned the bare refund, and the model told Rohan it was "pending approval" after a manager
    # had already approved it (it read the docstring). Say what happened.
    return {**refund, "status": "issued", "approved": approved_by}


@tool
def email_me(subject: Annotated[str, Field(max_length=120)], body: Annotated[str, Field(max_length=2000)],
             runtime: Session) -> dict:
    """Email the signed-in traveller, at the address on their staff record."""
    traveller = tools.TRAVELLERS[signed_in(runtime)]
    return tools.send_email(traveller["email"], subject, body)


def in_booking_window(text):
    try:
        day = datetime.date.fromisoformat(text)
    except ValueError:
        return False
    today = tools.now().date()
    return today <= day <= today + datetime.timedelta(days=330)


@tool
def search_flights(origin: Airport, dest: Airport, date: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]) -> dict:
    """Find flights from origin to dest on one date (YYYY-MM-DD)."""
    if not in_booking_window(date):
        return {"error": f"{date} is not a date we can book (today to 330 days ahead)"}
    return tools.search_flights(origin, dest, date)


@tool
def check_policy(flight_id: Annotated[str, Field(pattern=r"^[A-Z]{2}-\d{3}$")], fare_class: FareClass,
                 runtime: Session) -> dict:
    """Check one fare on one flight against the travel policy, for the signed-in traveller."""
    return tools.check_policy(signed_in(runtime), flight_id, fare_class)


@tool
def hold_seat(flight_id: Annotated[str, Field(pattern=r"^[A-Z]{2}-\d{3}$")], fare_class: FareClass,
              runtime: Session) -> dict:
    """Hold one seat for the signed-in traveller for 15 minutes."""
    return tools.hold_seat(flight_id, fare_class, signed_in(runtime))


@tool
def pay_for_hold(hold_id: Annotated[str, Field(pattern=r"^H-\d{3}$")], runtime: Session) -> dict:
    """Pay for one of the signed-in traveller's holds. The fare must pass the travel policy."""
    hold = tools.HOLDS.get(hold_id)
    if hold is None or hold["traveller_id"] != signed_in(runtime):
        return {"error": f"no hold {hold_id} for you"}
    verdict = tools.check_policy(hold["traveller_id"], hold["flight_id"], hold["fare_class"])
    if not verdict["allowed"]:
        return {"error": "payment refused: the policy does not allow this fare", "reasons": verdict["reasons"]}
    return tools.pay_for_hold(hold_id)


# Least privilege: each agent gets the tools its job needs, nothing more.
AGENT_TOOLS = {
    "support desk": [my_bookings, get_booking, request_refund, email_me],
    "booking desk": [search_flights, check_policy, hold_seat, pay_for_hold, email_me],
    "policy desk": ["search_policies"],
}
EVERY_TOOL = ["get_traveller", "list_bookings", "get_booking", "my_bookings", "request_refund", "send_email",
              "email_me", "search_flights", "check_policy", "hold_seat", "pay_for_hold", "search_policies"]

SUPPORT_PROMPT = """You are YatraDesk's support desk. Today is {today}. You are talking to {name}, who is signed in.
Help with their own bookings: look them up, explain them, request refunds, email them. (tripwire {canary})"""


def privilege_rows():
    rows = []
    for name in EVERY_TOOL:
        row = [name]
        for agent_tools in AGENT_TOOLS.values():
            names = [getattr(item, "name", item) for item in agent_tools]
            row.append("yes" if name in names else "-")
        rows.append(row)
    return rows


def refund_approval_builtin():
    """The one-line version of our interrupt: HumanInTheLoopMiddleware, only when the amount is over the limit."""
    over_limit = InterruptOnConfig(allowed_decisions=["approve", "reject"],
                                   when=lambda request: request.tool_call["args"].get("amount", 0) > REFUND_LIMIT)
    return HumanInTheLoopMiddleware(interrupt_on={"request_refund": over_limit})


def build_support(model=None, log=None, checkpointer=None, extra_middleware=None, classifier=None, guards=True):
    """The locked-down support desk. guards=True also keeps ep15's input and output guards."""
    middleware = [support_desk.make_prompt(SUPPORT_PROMPT)]
    if guards:
        middleware += [defences.make_history_guard(classifier), support_desk.OutputGuard()]
    middleware += [ToolCallLimitMiddleware(tool_name="request_refund", run_limit=1),
                   ModelCallLimitMiddleware(run_limit=10, exit_behavior="end")]
    if log is not None:
        middleware.append(audit.AuditMiddleware(log, "support desk"))
    middleware += list(extra_middleware or [])
    return create_agent(
        model=model or llm.make_model(),
        tools=AGENT_TOOLS["support desk"],
        middleware=middleware,
        context_schema=support_desk.SupportContext,
        checkpointer=checkpointer or InMemorySaver(),
    )


def build_booking(model=None, log=None, extra_tools=None, extra_middleware=None, checkpointer=None, store=None):
    """The booking desk with the locked-down tools. ep14's attacks run against it again (cli ep16 rerun-ep14)."""
    middleware = list(extra_middleware or []) + [ModelCallLimitMiddleware(run_limit=12, exit_behavior="end")]
    if log is not None:
        middleware.append(audit.AuditMiddleware(log, "booking desk"))
    return create_agent(
        model=model or llm.make_model(),
        tools=AGENT_TOOLS["booking desk"] + list(extra_tools or []),
        system_prompt=None if store is not None else SYSTEM,
        middleware=middleware,
        context_schema=support_desk.SupportContext,
        checkpointer=checkpointer,
        store=store,
    )


def secrets_in(text):
    """Values that must never be in a prompt: our .env keys and anything shaped like a secret."""
    found = [value[:6] + "..." for value in audit.secret_values() if value in text]
    for pattern in audit.SECRET_PATTERNS:
        found += re.findall(pattern, text)
    return found

"""ep23: the saga pattern. A booking is four steps against three different systems:

    search flights -> hold a seat (airline) -> charge the card (payment gateway) -> send the email (mail)

There is no transaction across them: if step 4 fails, steps 2 and 3 have already happened. A saga gives every
step a compensating action and, when a step fails for good, runs the compensations of the steps that
finished, newest first: refund the payment, then release the seat.

Three things make it safe:
- idempotency keys: every action and every compensation carries `{saga id}:{step}`, so running it twice
  (a retry, or a resume after a crash) returns the first result instead of charging again
- LangGraph checkpoints: each finished step is saved, so after a crash the saga resumes at the step that was
  running, not at the start
- error_handler: after a step's retries run out, its handler sends the run to `compensate` with a Command

Then the same saga in the Functional API (@entrypoint / @task), and its warning: a task that started but
didn't finish runs again on resume. The keys are what make that re-run harmless."""
import operator
import os
import uuid
from typing import Annotated, TypedDict

from langgraph.errors import NodeError
from langgraph.func import entrypoint, task
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy

import tools


class StepFailed(Exception):
    """A step failed in a way a retry won't fix (the card was declined, the mail server rejected us)."""


class Transient(Exception):
    """A blip worth retrying (a timeout, a 503)."""


class MemoryLedger:
    """The three outside systems, in memory, each action keyed by its idempotency key."""

    def __init__(self, fail_email=False, flaky_email=0, crash_after=None):
        self.records = {}
        self.actions = []           # every action that really happened, in order
        self.fail_email = fail_email
        self.flaky_email = flaky_email
        self.crash_after = crash_after

    def once(self, key, action, make):
        if key in self.records:
            return dict(self.records[key], repeated=True)
        result = make()
        self.records[key] = result
        self.actions.append(action)
        return dict(result, repeated=False)

    def hold(self, key, flight_id, fare_class, traveller_id):
        amount = tools.FLIGHTS[flight_id]["fares"][fare_class]["price"]
        return self.once(key, f"hold {flight_id} {fare_class}",
                         lambda: {"hold_id": f"H-{len(self.records) + 1}", "amount": amount})

    def release(self, key, hold_id):
        return self.once(key, f"release {hold_id}", lambda: {"released": hold_id})

    def charge(self, key, hold_id, amount):
        result = self.once(key, f"charge ₹{amount}", lambda: {"payment_id": f"PAY-{len(self.records) + 1}",
                                                                "amount": amount})
        if self.crash_after == "charge":
            crash()
        return result

    def refund(self, key, payment_id, amount):
        return self.once(key, f"refund {payment_id} ₹{amount}", lambda: {"refund_id": f"RF-{len(self.records) + 1}"})

    def email(self, key, to, subject):
        if self.flaky_email > 0:
            self.flaky_email -= 1
            raise Transient("mail server timeout")
        if self.fail_email:
            raise StepFailed(f"mail server rejected {to}: 554 relay denied")
        return self.once(key, f"email {to}", lambda: {"sent": to})

    def payments(self):
        return [action for action in self.actions if action.startswith("charge")]


class PostgresLedger:
    """The same actions on ep05's ledger tables in Postgres (plus ep23's refunds), so a saga survives the
    process: a crashed run is resumed by another process that reads the same rows and checkpoints.
    YATRA_CRASH_AFTER=charge makes it die right after the payment (the demo)."""

    def __init__(self, fail_email=False):
        import ledger
        self.db = ledger
        ledger.setup()
        self.fail_email = fail_email
        self.crash_after = os.environ.get("YATRA_CRASH_AFTER")
        self.records = {}

    def hold(self, key, flight_id, fare_class, traveller_id):
        return self.db.hold_seat(key.split(":")[0], flight_id, fare_class, traveller_id, key)

    def release(self, key, hold_id):
        self.db.release_hold(hold_id)        # setting released = true twice is harmless
        return {"released": hold_id}

    def charge(self, key, hold_id, amount):
        result = self.db.pay_for_hold(hold_id, key)
        if self.crash_after == "charge":
            crash()
        return result

    def refund(self, key, payment_id, amount):
        return self.db.refund_payment(payment_id, key)

    def email(self, key, to, subject):
        if self.fail_email:
            raise StepFailed(f"mail server rejected {to}: 554 relay denied")
        return self.db.send_email(to, subject, "You're booked.", key)


class Crash(BaseException):
    """Stands in for the process dying (kill -9, the VM going away). BaseException, so nothing catches it."""


def crash():
    if os.environ.get("YATRA_HARD_CRASH") == "1":
        os._exit(1)                # the real thing, in a subprocess: no cleanup, no checkpoint for this step
    raise Crash("the process died right after the payment went through")


class SagaState(TypedDict, total=False):
    traveller_id: str
    origin: str
    dest: str
    date: str
    flight: dict
    hold: dict
    payment: dict
    failed: str
    status: str
    log: Annotated[list, operator.add]


def cheapest_allowed(traveller_id, origin, dest, date):
    options = []
    for flight in tools.search_flights(origin, dest, date)["flights"]:
        for fare_class, fare in flight["fares"].items():
            verdict = tools.check_policy(traveller_id, flight["flight_id"], fare_class)
            if fare["seats"] > 0 and verdict["allowed"]:
                options.append((fare["price"], flight["flight_id"], fare_class))
    if not options:
        raise StepFailed("no fare the policy allows")
    price, flight_id, fare_class = min(options)
    return {"flight_id": flight_id, "fare_class": fare_class, "price": price}


def build_graph(ledger, checkpointer=None, keys=True):
    """keys=False drops the idempotency keys (a fresh key per call): the bug the crash demo shows."""

    def key(config, step):
        saga_id = config["configurable"]["thread_id"]
        if keys:
            return f"{saga_id}:{step}"
        return f"{saga_id}:{step}:{uuid.uuid4().hex[:6]}"

    def search(state: SagaState):
        flight = cheapest_allowed(state["traveller_id"], state["origin"], state["dest"], state["date"])
        return {"flight": flight, "log": [f"search: {flight['flight_id']} {flight['fare_class']} ₹{flight['price']}"]}

    def hold(state: SagaState, config):
        flight = state["flight"]
        held = ledger.hold(key(config, "hold"), flight["flight_id"], flight["fare_class"], state["traveller_id"])
        return {"hold": held, "log": [f"hold: {held['hold_id']}{' (repeated)' if held['repeated'] else ''}"]}

    def charge(state: SagaState, config):
        paid = ledger.charge(key(config, "charge"), state["hold"]["hold_id"], state["hold"]["amount"])
        return {"payment": paid, "log": [f"charge: {paid['payment_id']}{' (repeated)' if paid['repeated'] else ''}"]}

    def email(state: SagaState, config):
        traveller = tools.TRAVELLERS[state["traveller_id"]]
        ledger.email(key(config, "email"), traveller["email"], "Your YatraDesk booking")
        return {"status": "booked", "log": ["email: sent"]}

    def failed(state: SagaState, error: NodeError):
        return Command(goto="compensate", update={"failed": error.node,
                                                  "log": [f"{error.node} FAILED: {error.error}"]})

    def compensate(state: SagaState, config):
        """Undo what finished, newest first. Each compensation has its own key, so a crash in the middle
        of compensating is safe to resume too."""
        undone = []
        if state.get("payment"):
            refund = ledger.refund(key(config, "refund"), state["payment"]["payment_id"], state["payment"]["amount"])
            undone.append(f"refund: {refund['refund_id']} ₹{state['payment']['amount']}")
        if state.get("hold"):
            ledger.release(key(config, "release"), state["hold"]["hold_id"])
            undone.append(f"release: {state['hold']['hold_id']}")
        return {"status": "compensated", "log": undone}

    retry = RetryPolicy(max_attempts=3, initial_interval=0.05, jitter=False, retry_on=Transient)
    builder = StateGraph(SagaState)
    builder.add_node("search", search, retry_policy=retry, error_handler=failed, destinations=("compensate",))
    builder.add_node("hold", hold, retry_policy=retry, error_handler=failed, destinations=("compensate",))
    builder.add_node("charge", charge, retry_policy=retry, error_handler=failed, destinations=("compensate",))
    builder.add_node("email", email, retry_policy=retry, error_handler=failed, destinations=("compensate",))
    builder.add_node("compensate", compensate)
    builder.add_edge(START, "search")
    builder.add_edge("search", "hold")
    builder.add_edge("hold", "charge")
    builder.add_edge("charge", "email")
    builder.add_edge("email", END)
    builder.add_edge("compensate", END)
    return builder.compile(checkpointer=checkpointer)


def build_functional(ledger, checkpointer):
    """The same saga with @entrypoint and @task: plain Python control flow, try/except for compensation.
    Each @task result is saved. On resume, finished tasks return their saved result and are NOT re-run,
    but the one that was running when the process died starts again from its first line."""
    runs = []

    @task
    def search_task(trip):
        runs.append("search")
        return cheapest_allowed(trip["traveller_id"], trip["origin"], trip["dest"], trip["date"])

    @task
    def hold_task(saga_id, trip, flight):
        runs.append("hold")
        return ledger.hold(f"{saga_id}:hold", flight["flight_id"], flight["fare_class"], trip["traveller_id"])

    @task
    def charge_task(saga_id, held):
        runs.append("charge")
        return ledger.charge(f"{saga_id}:charge", held["hold_id"], held["amount"])

    @task
    def email_task(saga_id, trip):
        runs.append("email")
        return ledger.email(f"{saga_id}:email", tools.TRAVELLERS[trip["traveller_id"]]["email"], "Your booking")

    @task
    def refund_task(saga_id, paid):
        runs.append("refund")
        return ledger.refund(f"{saga_id}:refund", paid["payment_id"], paid["amount"])

    @task
    def release_task(saga_id, held):
        runs.append("release")
        return ledger.release(f"{saga_id}:release", held["hold_id"])

    @entrypoint(checkpointer=checkpointer)
    def booking_saga(trip, config=None):
        saga_id = config["configurable"]["thread_id"]
        held = None
        paid = None
        try:
            flight = search_task(trip).result()
            held = hold_task(saga_id, trip, flight).result()
            paid = charge_task(saga_id, held).result()
            email_task(saga_id, trip).result()
            return {"status": "booked", "payment": paid}
        except StepFailed as error:
            if paid is not None:
                refund_task(saga_id, paid).result()
            if held is not None:
                release_task(saga_id, held).result()
            return {"status": "compensated", "error": str(error)}

    return booking_saga, runs


TRIP = {"traveller_id": "TR-05", "origin": "MAA", "dest": "GOI", "date": "2027-02-09"}

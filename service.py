"""ep22: the YatraDesk API we deploy: ep21's app, plus bookings that live in Postgres.

    POST /bookings                 {"request": "..."}  runs the ep05 booking graph until it asks for approval
    GET  /bookings/{id}            where that booking is: waiting, done, or drained mid-run
    POST /bookings/{id}/decision   {"action": "approve" | "edit" | "reject", ...}  resumes it
    POST /bookings/{id}/resume     carries on a run that a shutdown drained
    GET  /ready                    can we reach Postgres? (the healthcheck asks /health, which is cheaper)

LangGraph runs as a library inside our own FastAPI process, with a PostgresSaver checkpointer. Every step
is saved in Postgres, so a booking paused for approval survives `docker compose restart app`: a new process
reads the same thread and carries on. On SIGTERM, runs still going are drained (ep21's RunControl).
Config comes from the environment only: DATABASE_URL, OPENROUTER_API_KEY, YATRA_MODE.

    uvicorn service:app --port 8000"""
import uuid

from fastapi import HTTPException
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.errors import GraphDrained
from langgraph.runtime import RunControl
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from pydantic import BaseModel

import booking_flow
import budget
import ledger
import memory
from app import create_app

RUNNING = set()            # the RunControl of every graph run in progress, so shutdown can drain them


class BookingRequest(BaseModel):
    request: str


class Decision(BaseModel):
    action: str
    fare_class: str | None = None
    reason: str | None = None


class Bookings:
    """Opened on first use, so the app starts (and /health answers) even before Postgres is up."""

    def __init__(self):
        self.pool = None
        self.graph = None

    def get(self):
        if self.graph is None:
            self.pool = ConnectionPool(memory.DB_URL, min_size=1, max_size=8, open=True,
                                       kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
            checkpointer = PostgresSaver(self.pool)
            checkpointer.setup()
            ledger.setup()
            self.graph = booking_flow.build(checkpointer)
        return self.graph

    def close(self):
        if self.pool is not None:
            self.pool.close()


def drain_all():
    for control in list(RUNNING):
        control.request_drain("shutdown")


bookings = Bookings()
app = create_app(on_shutdown=[bookings.close], on_sigterm=[drain_all])


def run(graph_input, thread_id):
    graph = bookings.get()
    config = {"configurable": {"thread_id": thread_id}}
    control = RunControl()
    RUNNING.add(control)
    try:
        graph.invoke(graph_input, config, control=control)
    except GraphDrained:
        pass                                   # saved at a step boundary: a new process can resume it
    finally:
        RUNNING.discard(control)
    return describe(thread_id)


def describe(thread_id):
    snapshot = bookings.get().get_state({"configurable": {"thread_id": thread_id}})
    if not snapshot.values:
        raise HTTPException(404, f"no booking {thread_id}")
    values = snapshot.values
    if snapshot.interrupts:
        status = "waiting_for_approval"
    elif snapshot.next:
        status = "in_progress"
    else:
        status = "done"
    return {"id": thread_id, "status": status, "steps": values.get("steps", []), "next": list(snapshot.next),
            "question": snapshot.interrupts[0].value if snapshot.interrupts else None,
            "payment": values.get("payment"), "reply": values.get("reply"),
            "trip": values.get("trip"), "options": values.get("options", []), "choice": values.get("choice")}


@app.get("/ready")
def ready():
    with ledger.connect() as conn:
        conn.execute("SELECT 1")
    return {"ready": True}


@app.post("/bookings")
def start_booking(body: BookingRequest):
    budget.guard()                         # two model calls per booking (parse, confirm): check today's spend
    return run({"request": body.request, "steps": []}, f"bk-{uuid.uuid4().hex[:10]}")


@app.get("/bookings/{thread_id}")
def get_booking(thread_id: str):
    return describe(thread_id)


@app.post("/bookings/{thread_id}/resume")
def resume(thread_id: str):
    """A run drained by a shutdown carries on from its last saved step."""
    if describe(thread_id)["status"] != "in_progress":
        raise HTTPException(409, f"booking {thread_id} is not in progress")
    budget.guard()
    return run(None, thread_id)


@app.post("/bookings/{thread_id}/decision")
def decide(thread_id: str, decision: Decision):
    current = describe(thread_id)
    if current["status"] == "in_progress":
        return run(None, thread_id)            # drained mid-run: just carry on
    if current["status"] != "waiting_for_approval":
        raise HTTPException(409, f"booking {thread_id} is {current['status']}")
    budget.guard()
    return run(Command(resume=decision.model_dump(exclude_none=True)), thread_id)

"""ep21: graceful shutdown with LangGraph's RunControl (langgraph 1.2+).

A deploy sends SIGTERM. Killing a booking halfway can leave a seat held and nobody to pay for it. With
`graph.invoke(..., control=control)`, a SIGTERM handler calls `control.request_drain()`: the run finishes the
step it is in, saves a checkpoint, and raises GraphDrained. The new process resumes the same thread with
`graph.invoke(None, config)` and carries on from the next step."""
import operator
import os
import signal
import threading
import time
from typing import Annotated, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphDrained
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import RunControl

STEPS = ["search", "hold", "pay", "email"]


class RunState(TypedDict):
    done: Annotated[list, operator.add]


def make_step(name, seconds):
    def step(state: RunState):
        time.sleep(seconds)            # stands in for the real work of this step
        return {"done": [name]}
    return step


def build(checkpointer, seconds=0.5):
    builder = StateGraph(RunState)
    for name in STEPS:
        builder.add_node(name, make_step(name, seconds))
    builder.add_edge(START, STEPS[0])
    for first, second in zip(STEPS, STEPS[1:]):
        builder.add_edge(first, second)
    builder.add_edge(STEPS[-1], END)
    return builder.compile(checkpointer=checkpointer)


def demo(sigterm_after=0.7, seconds=0.5):
    """Start a 4-step run, send ourselves SIGTERM partway through, then resume it as a new process would."""
    graph = build(InMemorySaver(), seconds)
    config = {"configurable": {"thread_id": "drain-demo"}}
    control = RunControl()
    previous = signal.signal(signal.SIGTERM, lambda signum, frame: control.request_drain("SIGTERM"))
    timer = threading.Timer(sigterm_after, os.kill, (os.getpid(), signal.SIGTERM))
    log = []
    start = time.perf_counter()
    timer.start()
    try:
        graph.invoke({"done": []}, config, control=control)
        log.append("finished without draining")
    except GraphDrained as drained:
        snapshot = graph.get_state(config)
        log.append(f"{time.perf_counter() - start:.2f} s: drained ({drained.reason}) after {snapshot.values['done']}, "
                   f"next: {list(snapshot.next)}")
    finally:
        timer.cancel()
        signal.signal(signal.SIGTERM, previous)
    result = graph.invoke(None, config)
    log.append(f"resumed: {result['done']}")
    return log, result

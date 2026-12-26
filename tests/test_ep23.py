import subprocess
import sys
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

import saga
from test_ep04 import needs_postgres

ROOT = Path(__file__).resolve().parent.parent


def run_graph(ledger, keys=True, thread="t1"):
    graph = saga.build_graph(ledger, InMemorySaver(), keys=keys)
    return graph, graph.invoke(dict(saga.TRIP, log=[]), {"configurable": {"thread_id": thread}})


def test_happy_path_books_in_order():
    ledger = saga.MemoryLedger()
    graph, out = run_graph(ledger)
    assert out["status"] == "booked"
    assert [action.split()[0] for action in ledger.actions] == ["hold", "charge", "email"]


def test_email_fails_so_refund_then_release_in_reverse():
    ledger = saga.MemoryLedger(fail_email=True)
    graph, out = run_graph(ledger)
    assert out["status"] == "compensated"
    assert out["failed"] == "email"
    assert [action.split()[0] for action in ledger.actions] == ["hold", "charge", "refund", "release"]


def test_a_transient_email_error_is_retried_not_compensated():
    ledger = saga.MemoryLedger(flaky_email=2)
    graph, out = run_graph(ledger)
    assert out["status"] == "booked"
    assert "refund" not in " ".join(ledger.actions)


def test_crash_after_payment_resumes_without_charging_twice():
    for keys, payments in [(True, 1), (False, 2)]:
        ledger = saga.MemoryLedger(crash_after="charge")
        graph = saga.build_graph(ledger, InMemorySaver(), keys=keys)
        config = {"configurable": {"thread_id": "crash"}}
        with pytest.raises(saga.Crash):
            graph.invoke(dict(saga.TRIP, log=[]), config)
        assert graph.get_state(config).next == ("charge",)
        ledger.crash_after = None
        assert graph.invoke(None, config)["status"] == "booked"
        assert len(ledger.payments()) == payments


def test_functional_api_reruns_only_the_unfinished_task():
    ledger = saga.MemoryLedger(crash_after="charge")
    booking_saga, runs = saga.build_functional(ledger, InMemorySaver())
    config = {"configurable": {"thread_id": "f"}}
    with pytest.raises(saga.Crash):
        booking_saga.invoke(saga.TRIP, config)
    ledger.crash_after = None
    result = booking_saga.invoke(None, config)
    assert result["status"] == "booked"
    assert runs == ["search", "hold", "charge", "charge", "email"]
    assert len(ledger.payments()) == 1


def test_functional_compensates_too():
    ledger = saga.MemoryLedger(fail_email=True)
    booking_saga, runs = saga.build_functional(ledger, InMemorySaver())
    assert booking_saga.invoke(saga.TRIP, {"configurable": {"thread_id": "g"}})["status"] == "compensated"
    assert runs[-2:] == ["refund", "release"]


@needs_postgres
def test_a_real_process_crash_resumes_from_postgres():
    done = subprocess.run([sys.executable, "cli.py", "ep23", "crash"], cwd=ROOT, capture_output=True, text=True,
                          timeout=120)
    assert "exited with code 1" in done.stdout
    assert "charge: PAY-" in done.stdout and "(repeated)" in done.stdout
    assert "payments: 1 (keys on)" in done.stdout

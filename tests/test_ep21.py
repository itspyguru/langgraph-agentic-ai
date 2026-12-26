import asyncio

import pytest
from fastapi.testclient import TestClient

import app as app_module
import drain
import loadtest
from bulkhead import Bulkhead, Overloaded


def test_bulkhead_sheds_when_running_and_queue_are_full():
    async def scenario():
        pool = Bulkhead("book", size=1, queue=1, max_wait=5)
        release = asyncio.Event()

        async def hold():
            async with pool:
                await release.wait()
        first = asyncio.create_task(hold())
        await asyncio.sleep(0)
        second = asyncio.create_task(hold())
        await asyncio.sleep(0)
        with pytest.raises(Overloaded):
            async with pool:
                pass
        release.set()
        await asyncio.gather(first, second)
        return pool.shed
    assert asyncio.run(scenario()) == 1


def test_bulkhead_gives_up_after_max_wait():
    async def scenario():
        pool = Bulkhead("ask", size=1, queue=10, max_wait=0.05)
        async with pool:
            with pytest.raises(Overloaded):
                async with pool:
                    pass
    asyncio.run(scenario())


def test_protected_app_queues_ingest_and_the_worker_indexes_it():
    application = app_module.create_app("protected")
    with TestClient(application) as client:
        response = client.post("/ingest", json={"name": "new.md", "text": "rule " * 200})
        assert response.status_code == 202
        for _ in range(100):
            if client.get("/health").json()["indexed"] == 1:
                break
            asyncio.run(asyncio.sleep(0.02))
        assert client.get("/health").json()["indexed"] == 1
        assert client.post("/book", json={"text": "DEL to BOM"}).json()["flights"] > 0


def test_rag_down_fails_fast_in_protected_mode_and_booking_still_works():
    application = app_module.create_app("protected")
    application.state.desk.search_timeout = 0.05
    with TestClient(application) as client:
        client.post("/faults/rag?down=true")
        assert client.post("/ask", json={"text": "lounge?"}).status_code == 503
        assert client.post("/book", json={"text": "DEL to BOM"}).status_code == 200


def test_naive_ingest_runs_inside_the_request():
    application = app_module.create_app("naive")
    with TestClient(application) as client:
        assert client.post("/ingest", json={"name": "a.md", "text": "x" * 500}).json() == {"indexed": "a.md"}


def test_summarise_counts_statuses_and_percentiles():
    results = [{"path": "/book", "status": 200, "seconds": 0.1 * number, "sent_at": 1.0} for number in range(1, 11)]
    results += [{"path": "/book", "status": 429, "seconds": 0.001, "sent_at": 1.0},
                {"path": "/book", "status": "timeout", "seconds": 10.0, "sent_at": 1.0}]
    summary = loadtest.summarise(results, "/book")
    assert summary["sent"] == 12
    assert summary["ok"] == 10
    assert summary["statuses"]["429"] == 1
    assert summary["p95_ok"] == pytest.approx(1.0)
    assert summary["error_rate"] == pytest.approx(2 / 12)


def test_drain_stops_at_a_step_boundary_and_resumes():
    log, result = drain.demo(sigterm_after=0.15, seconds=0.1)
    assert "drained (SIGTERM)" in log[0]
    assert result["done"] == drain.STEPS

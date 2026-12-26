import asyncio
import random

import pytest

import faults
import fallback_graph
import gateway


class Clock:
    """A clock we move by hand, so the bucket and the breaker are tested without sleeping."""

    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_token_bucket_allows_a_burst_then_refills():
    clock = Clock()
    bucket = gateway.TokenBucket(rate=2, capacity=3, clock=clock)
    assert [bucket.try_take() for _ in range(4)] == [True, True, True, False]
    assert bucket.wait_needed() == pytest.approx(0.5)
    clock.now = 0.5
    assert bucket.try_take()
    assert not bucket.try_take()


def test_token_bucket_raises_when_the_wait_is_too_long():
    bucket = gateway.TokenBucket(rate=1, capacity=1, clock=Clock())
    bucket.try_take()
    with pytest.raises(gateway.RateLimited):
        asyncio.run(bucket.acquire(max_wait=0.1))


def test_breaker_opens_after_threshold_and_half_opens_later():
    clock = Clock()
    breaker = gateway.CircuitBreaker(threshold=2, reset_after=10, clock=clock)
    breaker.record_failure()
    assert breaker.allow()
    breaker.record_failure()
    assert breaker.state == "open"
    assert not breaker.allow()
    clock.now = 10
    assert breaker.allow()
    assert breaker.state == "half-open"
    breaker.record_failure()
    assert breaker.state == "open"
    clock.now = 20
    assert breaker.allow()
    breaker.record_success()
    assert breaker.state == "closed"


def no_sleep_log():
    waits = []

    async def sleep(seconds):
        waits.append(seconds)
    return waits, sleep


def test_retry_waits_at_least_retry_after_and_stops_on_a_bad_request():
    waits, sleep = no_sleep_log()
    provider = gateway.FakeProvider("A", ["429"], latency=0, retry_after=2.0)
    reply, tries = asyncio.run(gateway.with_retry(lambda: provider.complete([]), sleep=sleep, rng=random.Random(1)))
    assert tries == 2
    assert waits[0] >= 2.0
    bad = gateway.FakeProvider("A", ["bad"], latency=0)
    with pytest.raises(gateway.ProviderError):
        asyncio.run(gateway.with_retry(lambda: bad.complete([]), sleep=sleep))
    assert bad.calls == 1


def test_full_jitter_stays_under_the_exponential_cap():
    rng = random.Random(0)
    for attempt in range(6):
        assert 0 <= gateway.backoff_delay(attempt, base=0.2, cap=1.0, rng=rng) <= min(1.0, 0.2 * 2 ** attempt)


def test_every_fault_scenario_is_caught_by_the_right_part():
    rows = {row["scenario"]: row for row in asyncio.run(faults.scenarios())}
    assert rows["healthy"]["served_by"] == "model-A"
    assert rows["model A hangs"]["served_by"] == "model-B"
    assert rows["model A hangs"]["attempts"] == 4
    assert rows["model A fails twice, then works"]["served_by"] == "model-A"
    assert rows["model A says 400 bad request"]["attempts"] == 2
    assert rows["model A down, call 3"]["a_calls_so_far"] == 9
    assert rows["model A down, call 4"]["a_calls_so_far"] == 9
    assert rows["1 s later, A is back"]["served_by"] == "model-A"
    assert rows["12 calls at once, A limited to 5/s"]["served_by"] == "model-A x5, model-B x7"
    assert rows["A and B both down, answer cached"]["served_by"] == "cache"
    assert rows["A and B both down, nothing cached"]["served_by"] == "refusal"


def test_faulty_wraps_a_provider():
    inner = gateway.FakeProvider("real", latency=0)
    wrapped = gateway.Faulty(inner, plan=["error"])
    with pytest.raises(gateway.ProviderError):
        asyncio.run(wrapped.complete([]))
    assert asyncio.run(wrapped.complete([])).text == "answer from real"


def test_graph_error_handler_reroutes_to_model_b_then_refuses():
    a = gateway.FakeProvider("A", ["hang"] * 3, latency=0)
    b = gateway.FakeProvider("B", latency=0)
    out = asyncio.run(fallback_graph.build_graph(a, b, timeout=0.05).ainvoke({"question": "hi", "errors": []}))
    assert out["served_by"] == "B"
    assert a.calls == 3
    assert "NodeTimeoutError" in out["errors"][0]
    a = gateway.FakeProvider("A", then="error", latency=0)
    b = gateway.FakeProvider("B", then="error", latency=0)
    out = asyncio.run(fallback_graph.build_graph(a, b, timeout=0.05).ainvoke({"question": "hi", "errors": []}))
    assert out["served_by"] == "refusal"
    assert out["answer"] == gateway.REFUSAL


def test_middleware_order_decides_whether_b_is_retried():
    counts = {}
    for order in ["fallback-outside", "retry-outside"]:
        a = fallback_graph.FlakyModel(name="A")
        b = fallback_graph.FlakyModel(name="B", fails=1)
        agent = fallback_graph.middleware_agent(a, b, order=order, delay=0.0)
        result = agent.invoke({"messages": [("user", "hi")]})
        assert result["messages"][-1].content == "answer from B"
        counts[order] = (a.calls, b.calls)
    assert counts == {"fallback-outside": (3, 2), "retry-outside": (2, 2)}

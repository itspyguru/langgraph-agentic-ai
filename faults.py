"""ep18: fault injection. Each scenario breaks the fake providers in one way and shows which part of the
gateway catches it. No real model, no real outage, $0. Times are small (0.3 s timeouts) so it films fast."""
import asyncio
import random
import time

from gateway import CircuitBreaker, FakeProvider, Gateway, Route, TokenBucket

QUESTION = [{"role": "user", "content": "Can Kavya fly business class to Mumbai?"}]


def chain(plan_a=(), then_a="ok", plan_b=(), then_b="ok", bucket=None, breaker=None):
    a = FakeProvider("model-A", plan_a, then_a)
    b = FakeProvider("model-B", plan_b, then_b)
    routes = [Route(a, timeout=0.3, attempts=3, breaker=breaker or CircuitBreaker(3, 1.0), bucket=bucket),
              Route(b, timeout=0.3, attempts=2, breaker=CircuitBreaker(3, 1.0))]
    return Gateway(routes, rng=random.Random(7), base=0.1), a, b


async def one(gateway, label, tripped):
    answer = await gateway.complete(QUESTION)
    return {"scenario": label, "tripped": tripped, "served_by": answer.source, "attempts": answer.attempts,
            "seconds": round(answer.seconds, 2), "events": answer.events}


async def scenarios():
    rows = []
    gateway, a, b = chain()
    rows.append(await one(gateway, "healthy", "nothing"))

    gateway, a, b = chain(plan_a=["hang", "hang", "hang"])
    rows.append(await one(gateway, "model A hangs", "timeout x3, then fallback to B"))

    gateway, a, b = chain(plan_a=["error", "error"])
    rows.append(await one(gateway, "model A fails twice, then works", "retry with backoff"))

    gateway, a, b = chain(plan_a=["429"])
    rows.append(await one(gateway, "model A says 429, Retry-After 0.5 s", "retry waits for Retry-After"))

    gateway, a, b = chain(plan_a=["bad"])
    rows.append(await one(gateway, "model A says 400 bad request", "no retry: straight to B"))

    # The breaker: model A is down for good. The first 3 calls each pay for 3 tries, then it opens.
    gateway, a, b = chain(then_a="error")
    for number in range(1, 6):
        row = await one(gateway, f"model A down, call {number}", "")
        row["tripped"] = "breaker open: A skipped" if row["attempts"] == 1 else "retries, then B"
        row["a_calls_so_far"] = a.calls
        rows.append(row)
    await asyncio.sleep(1.05)          # reset_after = 1 s: the breaker lets one probe through
    a.then = "ok"                      # and model A has come back
    row = await one(gateway, "1 s later, A is back", "half-open probe works, breaker closes")
    row["a_calls_so_far"] = a.calls
    rows.append(row)

    # The token bucket: 5 calls a second, a burst of 5 allowed, 12 calls arrive at once.
    gateway, a, b = chain(bucket=TokenBucket(rate=5, capacity=5))
    gateway.routes[0].max_wait = 0.0
    answers = await asyncio.gather(*(gateway.complete(QUESTION) for _ in range(12)))
    served = {}
    for answer in answers:
        served[answer.source] = served.get(answer.source, 0) + 1
    rows.append({"scenario": "12 calls at once, A limited to 5/s", "tripped": "token bucket: overflow to B",
                 "served_by": ", ".join(f"{name} x{count}" for name, count in served.items()),
                 "attempts": sum(answer.attempts for answer in answers),
                 "seconds": round(max(answer.seconds for answer in answers), 2), "events": []})

    gateway, a, b = chain(then_a="error", then_b="error")
    gateway.cache["can kavya fly business class to mumbai?"] = "No: business class needs a manager's approval (P-02)."
    rows.append(await one(gateway, "A and B both down, answer cached", "cached answer"))

    gateway, a, b = chain(then_a="error", then_b="error")
    rows.append(await one(gateway, "A and B both down, nothing cached", "polite refusal"))
    return rows


def jitter_table(clients=5, attempts=4, base=0.2, seed=3):
    """When 5 clients fail at the same moment: plain exponential backoff sends all 5 retries at the same
    instants, full jitter spreads them out."""
    rng = random.Random(seed)
    rows = []
    for client in range(clients):
        plain = [base * 2 ** attempt for attempt in range(attempts)]
        jittered = [rng.uniform(0, base * 2 ** attempt) for attempt in range(attempts)]
        rows.append({"client": client + 1, "plain": plain, "jitter": jittered})
    return rows


def run():
    start = time.perf_counter()
    rows = asyncio.run(scenarios())
    return rows, time.perf_counter() - start

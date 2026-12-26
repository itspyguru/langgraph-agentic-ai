"""ep21: backpressure, load shedding and bulkheads, by hand.

When 500 requests a second arrive and the model can only answer ~320, the extra requests have to go
somewhere. With no limit they wait in an invisible queue: every request gets slower, until all of them
time out. That is the failure we measure first.

Backpressure means the queue has a size, and when it is full we say so at once: 429 Too Many Requests with a
Retry-After header (load shedding). A bulkhead (the walls between a ship's compartments) gives each kind of
work its own pool and queue, so one flooded compartment, say RAG hanging, can't sink booking."""
import asyncio
import random


class Overloaded(Exception):
    """Shed this request: the pool is full and its queue is full too, or it waited too long."""

    def __init__(self, pool, reason, retry_after=1):
        super().__init__(f"{pool}: {reason}")
        self.pool = pool
        self.retry_after = retry_after


class Bulkhead:
    """At most `size` requests run at once and at most `queue` wait. A waiting request gives up after
    `max_wait` seconds: by then the client has probably given up too, so doing the work is a waste."""

    def __init__(self, name, size, queue, max_wait=1.0):
        self.name = name
        self.size = size
        self.queue = queue
        self.max_wait = max_wait
        self.slots = asyncio.Semaphore(size)
        self.running = 0
        self.waiting = 0
        self.shed = 0

    async def __aenter__(self):
        if self.running >= self.size and self.waiting >= self.queue:
            self.shed += 1
            raise Overloaded(self.name, f"{self.running} running, {self.waiting} waiting")
        self.waiting += 1
        try:
            await asyncio.wait_for(self.slots.acquire(), self.max_wait)
        except TimeoutError:
            self.shed += 1
            raise Overloaded(self.name, f"waited {self.max_wait:g} s for a slot") from None
        finally:
            self.waiting -= 1
        self.running += 1
        return self

    async def __aexit__(self, *exc):
        self.running -= 1
        self.slots.release()

    def stats(self):
        return {"running": self.running, "waiting": self.waiting, "shed": self.shed}


class Unbounded:
    """The naive version: one shared semaphore for the model, and an unlimited, invisible line in front of it."""

    def __init__(self, name, size):
        self.name = name
        self.slots = asyncio.Semaphore(size)
        self.waiting = 0

    async def __aenter__(self):
        self.waiting += 1
        await self.slots.acquire()
        self.waiting -= 1
        return self

    async def __aexit__(self, *exc):
        self.slots.release()

    def stats(self):
        return {"waiting": self.waiting}


class MockLLM:
    """Load tests never call the real model: 500 req/s for a minute would be ~30,000 calls, about $18.
    This one answers in `latency` seconds (+-30%), like Haiku on a short prompt, and costs nothing."""

    def __init__(self, latency=0.2, seed=1):
        self.latency = latency
        self.rng = random.Random(seed)
        self.calls = 0

    async def complete(self, prompt):
        self.calls += 1
        await asyncio.sleep(self.latency * self.rng.uniform(0.7, 1.3))
        return f"mock answer to: {prompt[:40]}"


class MockRetriever:
    """The RAG search. down=True makes it hang the way a stuck database connection does."""

    def __init__(self, latency=0.02):
        self.latency = latency
        self.down = False

    async def search(self, question):
        await asyncio.sleep(30 if self.down else self.latency)
        return [f"section about {question[:20]}"]


class MockEmbedder:
    """Embedding a chunk for the ingestion path: a call to an embedding model, ~50 ms."""

    def __init__(self, latency=0.05):
        self.latency = latency

    async def embed(self, chunk):
        await asyncio.sleep(self.latency)
        return [0.0]


def percentile(values, share):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(share * len(ordered)))]


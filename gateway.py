"""ep18: a model gateway. Every model call in YatraDesk can go through one place that decides what happens
when a provider is slow, busy or down.

Five parts, each one a few lines, built by hand:
    timeout          give up on a call that takes too long (asyncio.wait_for)
    retry            try again, waiting longer each time (exponential backoff), with jitter
    rate limit       a token bucket: never send a provider more than N calls a second
    circuit breaker  after K failures in a row, stop calling that provider for a while
    fallback chain   model A -> model B -> a cached answer -> a polite refusal

Providers are anything with `async complete(messages) -> Reply`. FakeProvider fails on purpose, so every
part can be tripped on camera without waiting for a real outage. OpenAIProvider talks to any
OpenAI-compatible endpoint: OpenRouter (ep18), or our own vLLM server on a Kaggle T4 (ep20)."""
import asyncio
import random
import time
from dataclasses import dataclass, field

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI, RateLimitError

REFUSAL = ("Sorry, our booking assistant can't answer right now. Nothing has been booked or charged. "
           "Please try again in a few minutes, or write to travel@yatradesk.example.")


class ProviderError(Exception):
    """A provider call failed. retryable: worth trying again. retry_after: seconds the provider asked us to wait."""

    def __init__(self, message, retryable=True, retry_after=None):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after


class RateLimited(ProviderError):
    """429: too many calls. Either the provider said so, or our own token bucket did."""


@dataclass
class Reply:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0


@dataclass
class Answer:
    """What the gateway hands back: the text, who served it, and everything that happened on the way."""
    text: str
    source: str
    attempts: int = 0
    seconds: float = 0.0
    cost: float = 0.0
    events: list = field(default_factory=list)


# --- 1. timeout --------------------------------------------------------------------------------------------

async def with_timeout(make_call, seconds):
    """Run one call, but stop waiting after `seconds`. A timeout is worth retrying: the next try may be fast."""
    try:
        return await asyncio.wait_for(make_call(), seconds)
    except TimeoutError:
        raise ProviderError(f"timed out after {seconds:g} s") from None


# --- 2. retry with backoff + jitter ---------------------------------------------------------------------------

def backoff_delay(attempt, base=0.2, cap=5.0, rng=random):
    """'Full jitter': a random wait between 0 and base * 2^attempt (at most cap).
    Without the randomness, 500 clients that failed together all retry together, and fail together again."""
    return rng.uniform(0, min(cap, base * 2 ** attempt))


async def with_retry(make_call, attempts=3, base=0.2, cap=5.0, sleep=asyncio.sleep, rng=random, log=None):
    """Call, and on a retryable error wait and call again, up to `attempts` times in all.
    A provider's Retry-After wins over our own backoff. Errors like a bad request or no credit fail at once."""
    for attempt in range(attempts):
        try:
            return await make_call(), attempt + 1
        except ProviderError as error:
            last_try = attempt == attempts - 1
            if not error.retryable or last_try:
                error.attempts = attempt + 1
                raise
            delay = backoff_delay(attempt, base, cap, rng)
            if error.retry_after is not None:
                delay = max(delay, error.retry_after)
            if log is not None:
                log.append(f"try {attempt + 1}: {error}, waiting {delay:.2f} s")
            await sleep(delay)


# --- 3. rate limit: a token bucket ----------------------------------------------------------------------------

class TokenBucket:
    """`rate` tokens drip into a bucket every second, up to `capacity`. Each call takes one.
    A full bucket allows a short burst. An empty one makes the caller wait, or go somewhere else."""

    def __init__(self, rate, capacity, clock=time.monotonic):
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.clock = clock
        self.last = clock()

    def refill(self):
        now = self.clock()
        self.tokens = min(self.capacity, self.tokens + (now - self.last) * self.rate)
        self.last = now

    def try_take(self):
        self.refill()
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False

    def wait_needed(self):
        """Seconds until one whole token is back."""
        self.refill()
        return max(0.0, (1 - self.tokens) / self.rate)

    async def acquire(self, max_wait=0.0, sleep=asyncio.sleep):
        """Take a token, waiting up to max_wait for one. Past that, raise RateLimited, so the gateway can
        send this call to the next provider instead of queueing it forever."""
        while not self.try_take():
            wait = self.wait_needed()
            if wait > max_wait:
                raise RateLimited(f"rate limit: next slot in {wait:.2f} s", retryable=False, retry_after=wait)
            await sleep(wait)


# --- 4. circuit breaker --------------------------------------------------------------------------------------

class CircuitBreaker:
    """closed: calls go through. After `threshold` failures in a row it opens: calls are refused at once,
    without waiting for the provider to time out again. After `reset_after` seconds it lets one call
    through (half-open). If that one works it closes, if it fails it opens again."""

    def __init__(self, threshold=3, reset_after=10.0, clock=time.monotonic):
        self.threshold = threshold
        self.reset_after = reset_after
        self.clock = clock
        self.failures = 0
        self.state = "closed"
        self.opened_at = 0.0

    def allow(self):
        if self.state == "open" and self.clock() - self.opened_at >= self.reset_after:
            self.state = "half-open"
            return True
        return self.state != "open"

    def record_success(self):
        self.failures = 0
        self.state = "closed"

    def record_failure(self):
        self.failures += 1
        if self.state == "half-open" or self.failures >= self.threshold:
            self.state = "open"
            self.opened_at = self.clock()


# --- 5. the gateway: the fallback chain -----------------------------------------------------------------------

@dataclass
class Route:
    """One provider in the chain, with its own limits. Each provider gets its own breaker and bucket:
    Haiku being down says nothing about Gemini."""
    provider: object
    timeout: float = 20.0
    attempts: int = 3
    breaker: CircuitBreaker = field(default_factory=CircuitBreaker)
    bucket: TokenBucket | None = None
    max_wait: float = 0.5


def cache_key(messages):
    """The fallback cache is keyed on the last user message (ep19 builds real caches)."""
    for message in reversed(messages):
        if message["role"] == "user":
            return " ".join(message["content"].lower().split())
    return ""


class Gateway:
    def __init__(self, routes, cache=None, sleep=asyncio.sleep, rng=None, base=0.2):
        self.routes = routes
        self.cache = {} if cache is None else cache   # last good answer per question: the third fallback
        self.sleep = sleep
        self.rng = rng or random.Random()
        self.base = base

    async def complete(self, messages):
        start = time.perf_counter()
        events = []
        attempts = 0
        for route in self.routes:
            name = route.provider.name
            if not route.breaker.allow():
                events.append(f"{name}: circuit open, skipped")
                continue
            if route.bucket is not None:
                try:
                    await route.bucket.acquire(route.max_wait, sleep=self.sleep)
                except RateLimited as error:
                    events.append(f"{name}: {error}, next provider")
                    continue
            log = []
            try:
                reply, tries = await with_retry(
                    lambda: with_timeout(lambda: route.provider.complete(messages), route.timeout),
                    attempts=route.attempts, base=self.base, sleep=self.sleep, rng=self.rng, log=log)
            except ProviderError as error:
                attempts += getattr(error, "attempts", 1)
                route.breaker.record_failure()
                events.extend(f"{name}: {line}" for line in log)
                events.append(f"{name}: failed ({error}), breaker {route.breaker.state}")
                continue
            attempts += tries
            route.breaker.record_success()
            events.extend(f"{name}: {line}" for line in log)
            self.cache[cache_key(messages)] = reply.text
            return Answer(reply.text, name, attempts, time.perf_counter() - start, reply.cost, events)
        cached = self.cache.get(cache_key(messages))
        if cached is not None:
            events.append("every provider failed: a cached answer")
            return Answer(cached, "cache", attempts, time.perf_counter() - start, 0.0, events)
        events.append("every provider failed, nothing cached: a polite refusal")
        return Answer(REFUSAL, "refusal", attempts, time.perf_counter() - start, 0.0, events)


# --- providers -----------------------------------------------------------------------------------------------

class FakeProvider:
    """A provider that does what its plan says, one entry per call, then `then` for every call after:
        "ok"     answer after `latency` seconds
        "error"  a 500, retryable
        "hang"   never answer (only a timeout gets us out)
        "429"    too many requests, with Retry-After: retry_after
        "bad"    a 400, not worth retrying"""

    def __init__(self, name, plan=(), then="ok", latency=0.05, retry_after=0.5, text=None):
        self.name = name
        self.plan = list(plan)
        self.then = then
        self.latency = latency
        self.retry_after = retry_after
        self.text = text or f"answer from {name}"
        self.calls = 0

    async def complete(self, messages):
        self.calls += 1
        outcome = self.plan.pop(0) if self.plan else self.then
        if outcome == "hang":
            await asyncio.sleep(3600)
        await asyncio.sleep(self.latency)
        if outcome == "error":
            raise ProviderError(f"{self.name} 500 internal error")
        if outcome == "429":
            raise RateLimited(f"{self.name} 429 too many requests", retry_after=self.retry_after)
        if outcome == "bad":
            raise ProviderError(f"{self.name} 400 bad request", retryable=False)
        return Reply(self.text, tokens_in=100, tokens_out=20)


class Faulty:
    """Wraps a real provider and injects faults from a plan first: a real model behind a fake outage."""

    def __init__(self, inner, plan=(), then="ok"):
        self.inner = inner
        self.name = inner.name
        self.plan = list(plan)
        self.then = then

    async def complete(self, messages):
        outcome = self.plan.pop(0) if self.plan else self.then
        if outcome == "ok":
            return await self.inner.complete(messages)
        return await FakeProvider(self.name, [outcome], latency=0).complete(messages)


class OpenAIProvider:
    """Any OpenAI-compatible chat endpoint. max_retries=0 on purpose: the OpenAI SDK retries twice by
    itself, and its hidden retries stacked under ours made one failing call into nine (ep18)."""

    def __init__(self, name, model, base_url, api_key, price_in=0.0, price_out=0.0, max_tokens=400, extra_body=None):
        self.name = name
        self.model = model
        self.price_in = price_in
        self.price_out = price_out
        self.max_tokens = max_tokens
        self.extra_body = extra_body
        self.client = AsyncOpenAI(base_url=base_url, api_key=api_key, max_retries=0)

    async def complete(self, messages):
        try:
            response = await self.client.chat.completions.create(
                model=self.model, messages=messages, max_tokens=self.max_tokens, extra_body=self.extra_body)
        except RateLimitError as error:
            retry_after = error.response.headers.get("retry-after")
            raise RateLimited(f"{self.name} 429", retry_after=float(retry_after) if retry_after else None) from None
        except APITimeoutError:
            raise ProviderError(f"{self.name} client timeout") from None
        except APIConnectionError as error:
            raise ProviderError(f"{self.name} connection error: {error}") from None
        except APIStatusError as error:
            retryable = error.status_code >= 500 or error.status_code == 408
            raise ProviderError(f"{self.name} {error.status_code}", retryable=retryable) from None
        except httpx.HTTPError as error:
            raise ProviderError(f"{self.name} {type(error).__name__}") from None
        usage = response.usage
        cost = usage.prompt_tokens * self.price_in + usage.completion_tokens * self.price_out
        return Reply(response.choices[0].message.content or "", usage.prompt_tokens, usage.completion_tokens, cost)


def openrouter(name, model, price_in, price_out, **kwargs):
    import llm
    return OpenAIProvider(name, model, llm.BASE_URL, llm.API_KEY, price_in, price_out, **kwargs)


def default_routes():
    """Model A is Haiku 5.5, model B is Gemini 2.5 Flash Lite, a different company's model: an outage at one
    provider rarely hits the other. Both through OpenRouter here. Prices per token, read 26 Dec 2026."""
    no_thinking = {"reasoning": {"enabled": False}}
    haiku = openrouter("haiku-5.5", "anthropic/claude-haiku-5.5", 0.10e-6, 0.50e-6, extra_body=no_thinking)
    gemini = openrouter("gemini-flash-lite", "google/gemini-2.5-flash-lite", 0.10e-6, 0.40e-6)
    return [Route(haiku, timeout=20), Route(gemini, timeout=20)]

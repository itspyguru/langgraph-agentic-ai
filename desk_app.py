"""ep28: the capstone. One YatraDesk API with every layer of the course on the path of a policy question.

    POST /desk/ask   {"text": "...", "user": "U-0001"}
        1. input guard      ep13's rules: an injection never reaches the model                   (400)
        2. exact cache      ep19, in Redis: the same question from anyone, answered in ~1 ms
        3. bulkhead         ep21: a pool with a bounded queue; when it is full, 429 + Retry-After
        4. retrieval        the three closest policy sections (BM25 by hand, so the image needs no torch)
        5. prompt version   ep27's flag in Redis: stable, or the canary for a sticky 5% of travellers
        6. model gateway    ep18: Haiku 5.5 -> Gemini 2.5 Flash Lite -> a cached answer -> a polite refusal
        7. online check     ep27: bad JSON or a made-up number; counted per version; the watcher rolls back
        8. trace            ep24: one OpenTelemetry span per request; to Langfuse Cloud if the keys are set
    POST /desk/feedback  {"trace_id": "...", "value": 1}   the traveller's thumbs (a Langfuse score, if set)
    GET  /desk/metrics   every layer's numbers on one screen (p50/p95, cost per request, per version)
    plus everything from ep21/ep22: /bookings (LangGraph + PostgresSaver), /health, /ready

YATRA_MOCK=1 swaps the model for a mock (0.3 s, $0) so the load test costs nothing; YATRA_MOCK_CANARY_BAD is the
share of the canary's mock answers that carry a made-up number, so a bad canary can be rolled back under load.

    uvicorn desk_app:app --port 8000"""
import asyncio
import hashlib
import json
import math
import os
import random
import re
import threading
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from pydantic import BaseModel

import guardrails
import llm_evals
import observability
import prompts
import release
from bulkhead import Bulkhead, Overloaded, percentile
from service import app

MOCK = os.environ.get("YATRA_MOCK") == "1"
CACHE_TTL = 300
WORD = re.compile(r"[a-z0-9₹]+")


class Ask(BaseModel):
    text: str
    user: str = "U-0000"


class Feedback(BaseModel):
    trace_id: str
    value: float
    comment: str | None = None


# ---- 4. retrieval: BM25 by hand over the 161 policy sections ----

STOP = set("""a an the of to in on for and or is are am be i me my we our you your it its do does did can could will
would what which who how much many when where why with at by from as this that there their them they if not no so
any get gets got have has after before about up out than then into each per""".split())


def words(text):
    return [word for word in WORD.findall(text.lower()) if word not in STOP]


class Retriever:
    """BM25 (ep09), in Python. The image has no torch, so no gte-small vectors: on the 20 golden questions the
    right section is in the top 3 for 15 (ep09's vector search: recall@5 0.89, BM25 0.77). The first version,
    TF-IDF with no stop words, found 12, and 9 when the question carried a PNR."""

    def __init__(self, k1=1.2, b=0.75):
        self.k1 = k1
        self.b = b
        self.terms = {}
        self.lengths = {}
        for section_id, section in llm_evals.sections().items():
            title = llm_evals.titles()[section_id.split("#")[0]]
            text = words(f"{title} {section.heading} {section.heading} {section.text}")    # heading counts twice
            self.terms[section_id] = Counter(text)
            self.lengths[section_id] = len(text)
        count = len(self.terms)
        self.average = sum(self.lengths.values()) / count
        self.postings = defaultdict(list)            # word -> the sections that have it: score only those
        for section_id, terms in self.terms.items():
            for word in terms:
                self.postings[word].append(section_id)
        seen = Counter({word: len(ids) for word, ids in self.postings.items()})
        self.idf = {word: math.log(1 + (count - n + 0.5) / (n + 0.5)) for word, n in seen.items()}

    def score(self, section_id, query):
        terms = self.terms[section_id]
        norm = self.k1 * (1 - self.b + self.b * self.lengths[section_id] / self.average)
        return sum(self.idf[word] * terms[word] * (self.k1 + 1) / (terms[word] + norm)
                   for word in query if word in terms)

    def search(self, question, k=3):
        query = set(words(question))
        candidates = {section_id for word in query for section_id in self.postings.get(word, ())}
        scored = sorted(((self.score(section_id, query), section_id) for section_id in candidates), reverse=True)
        return [section_id for score, section_id in scored[:k] if score > 0]


# ---- 6. the model: the ep18 gateway, or a mock for load tests ----

class MockDesk:
    """Answers in ~0.3 s with the first sentence of the best section. A share of the canary's answers carry a
    number that is in no section, so the online check catches them."""

    def __init__(self, canary_bad=0.0, latency=0.3, seed=28):
        self.canary_bad = canary_bad
        self.latency = latency
        self.rng = random.Random(seed)
        self.calls = 0

    async def answer(self, version, sources, canary, section_ids):
        self.calls += 1
        await asyncio.sleep(self.latency * self.rng.uniform(0.7, 1.3))
        best = sources.split("\n\n")[0].split(": ", 1)[-1]
        first = best.split(". ")[0].rstrip(".") if sources else "Our policies don't cover this"
        if canary and self.rng.random() < self.canary_bad:
            first += ", and there is a ₹9,999 fee"
        reply = {"answer": first + ".", "sources": section_ids[:1], "confidence": 0.9}
        return json.dumps(reply, ensure_ascii=False), 0.0, "mock"


class GatewayDesk:
    def __init__(self):
        from gateway import Gateway, default_routes
        self.gateway = Gateway(default_routes())
        self.calls = 0

    async def answer(self, version, prompt, canary, section_ids):
        self.calls += 1
        reply = await self.gateway.complete([{"role": "user", "content": prompt}])
        return reply.text, reply.cost, reply.source


# ---- 8. traces: one span per request; spans are counted, and exported only if Langfuse is set ----

class Counting(SpanProcessor):
    def __init__(self):
        self.ended = 0

    def on_end(self, span):
        self.ended += 1


class Metrics:
    """Every layer's counters, and the last 5,000 latencies, in this process."""

    def __init__(self):
        self.started = time.time()
        self.layers = Counter()
        self.seconds = defaultdict(lambda: deque(maxlen=5000))
        self.cost = defaultdict(float)
        self.versions = Counter()
        self.providers = Counter()
        self.feedback = Counter()

    def snapshot(self, desk):
        ok = list(self.seconds["answered"])
        cached = list(self.seconds["cache"])
        answered = self.layers["answered"]
        store_counts = {}
        flag = {}
        try:
            flag = desk.store.hgetall(release.FLAG)
            for version in {flag.get("stable"), flag.get("canary")} - {None}:
                requests, bad, _ = release.counts(desk.store, version)
                store_counts[version] = {"requests": requests, "bad": bad}
        except Exception as error:
            flag = {"error": type(error).__name__}
        return {
            "uptime": time.time() - self.started,
            "layers": dict(self.layers),
            "latency_ms": {"answered_p50": ms(percentile(ok, 0.5)), "answered_p95": ms(percentile(ok, 0.95)),
                           "cache_p50": ms(percentile(cached, 0.5)), "cache_p95": ms(percentile(cached, 0.95))},
            "cost": {"total": sum(self.cost.values()), "per_answer": sum(self.cost.values()) / answered
                     if answered else 0.0},
            "versions": dict(self.versions), "providers": dict(self.providers),
            "canary": {"flag": flag, "counts": store_counts, "events": desk.events},
            "bulkhead": desk.pool.stats(), "model_calls": desk.model.calls,
            "traces": {"spans": desk.spans.ended, "to_langfuse": desk.to_langfuse},
            "feedback": dict(self.feedback),
        }


def ms(value):
    return None if value is None else round(value * 1000, 1)


class DeskLayers:
    def __init__(self):
        self.store = release.connect()
        self.retriever = Retriever()
        self.pool = Bulkhead("desk", int(os.environ.get("YATRA_DESK_SLOTS", "32")),
                             queue=int(os.environ.get("YATRA_DESK_QUEUE", "64")), max_wait=1.0)
        self.model = MockDesk(float(os.environ.get("YATRA_MOCK_CANARY_BAD", "0"))) if MOCK else GatewayDesk()
        self.metrics = Metrics()
        self.events = []
        self.watching = threading.Lock()
        self.spans = Counting()
        provider = TracerProvider(resource=Resource.create({"service.name": "yatradesk-desk"}))
        provider.add_span_processor(self.spans)
        self.to_langfuse = observability.langfuse_configured()
        if self.to_langfuse:
            provider.add_span_processor(BatchSpanProcessor(observability.langfuse_exporter()))
        self.tracer = provider.get_tracer("yatradesk.desk")
        self.langfuse = observability.langfuse_client() if self.to_langfuse else None

    def watch(self):
        """One watcher at a time: the first load test logged the rollback twice, because two requests read the
        flag as 'canary' in the same millisecond and both rolled it back."""
        with self.watching:
            return release.watch(self.store)

    def sources(self, section_ids):
        return llm_evals.sources_for({"sections": section_ids})

    async def ask(self, body):
        start = time.perf_counter()
        metrics = self.metrics
        metrics.layers["requests"] += 1
        with self.tracer.start_as_current_span("desk.ask", attributes={"user.id": body.user,
                                                                        "langfuse.trace.name": "desk.ask"}) as span:
            trace_id = format(span.get_span_context().trace_id, "032x")
            hits = guardrails.rule_hits(body.text)
            if hits:
                metrics.layers["blocked_by_guard"] += 1
                span.set_attribute("yatradesk.layer", "guard")
                return 400, {"blocked": hits, "trace_id": trace_id}
            flag = await asyncio.to_thread(self.store.hgetall, release.FLAG)
            version = release.choose(self.store, body.user) if flag else prompts.STABLE
            # the prompt version is part of the key: the first load test shared one cache, so 92% of the canary's
            # travellers got stable's cached answers and the canary saw too few requests to be judged
            text = " ".join(body.text.lower().split())
            key = "cache:" + version + ":" + hashlib.sha256(text.encode()).hexdigest()[:24]
            cached = await asyncio.to_thread(self.store.get, key)
            if cached is not None:
                metrics.layers["cache_hits"] += 1
                metrics.seconds["cache"].append(time.perf_counter() - start)
                span.set_attribute("yatradesk.layer", "cache")
                return 200, dict(json.loads(cached), cached=True, trace_id=trace_id)
            try:
                async with self.pool:
                    return await self.answer(body, key, span, trace_id, start, flag, version)
            except Overloaded as error:
                metrics.layers["shed_429"] += 1
                span.set_attribute("yatradesk.layer", "bulkhead")
                return 429, {"error": str(error), "retry_after": error.retry_after, "trace_id": trace_id}

    async def answer(self, body, key, span, trace_id, start, flag, version):
        metrics = self.metrics
        section_ids = self.retriever.search(body.text)
        sources = self.sources(section_ids)
        canary = bool(flag) and version == flag.get("canary") and flag.get("state") == "canary"
        prompt = prompts.render(version, body.text, sources)
        text, cost, source = await self.model.answer(version, sources if MOCK else prompt, canary, section_ids)
        parsed = llm_evals.parse_json(text) or {}
        answer = str(parsed.get("answer", text))
        check = release.online_check({"answer": answer, "sources": parsed.get("sources"), "bad_format": not parsed},
                                     section_ids, sources, body.text)
        made_up = check["made_up"]
        bad = check["bad"]
        seconds = time.perf_counter() - start
        await asyncio.to_thread(release.record, self.store, version, bad, seconds)
        event = await asyncio.to_thread(self.watch)
        if event is not None:
            event["at_request"] = metrics.layers["requests"]
            self.events.append(event)
        metrics.layers["answered"] += 1
        metrics.layers["bad_answers"] += int(bad)
        metrics.versions[version] += 1
        metrics.providers[source] += 1
        metrics.cost[version] += cost
        metrics.seconds["answered"].append(seconds)
        result = {"answer": answer, "sources": section_ids, "version": version, "provider": source,
                  "made_up": made_up, "uncited": check["uncited"], "bad": bad, "cost": cost, "trace_id": trace_id}
        if not bad and source not in ("cache", "refusal"):
            await asyncio.to_thread(self.store.set, key, json.dumps(result), ex=CACHE_TTL)
        span.set_attributes({"yatradesk.layer": "model", "yatradesk.prompt_version": version,
                             "yatradesk.provider": source, "yatradesk.cost_usd": cost, "yatradesk.bad": bad,
                             "langfuse.observation.output": answer[:500]})
        return 200, result


desk = None


def layers():
    global desk
    if desk is None:
        desk = DeskLayers()
    return desk


@app.post("/desk/ask")
async def desk_ask(body: Ask):
    from fastapi.responses import JSONResponse
    status, payload = await layers().ask(body)
    headers = {"Retry-After": str(payload["retry_after"])} if status == 429 else None
    return JSONResponse(payload, status_code=status, headers=headers)


@app.post("/desk/feedback")
async def desk_feedback(body: Feedback):
    current = layers()
    current.metrics.feedback["up" if body.value >= 1 else "down"] += 1
    if current.langfuse is not None:
        current.langfuse.create_score(name="user_feedback", value=float(body.value), trace_id=body.trace_id,
                                      data_type="BOOLEAN", comment=body.comment)
    return {"ok": True}


@app.get("/desk/metrics")
async def desk_metrics():
    return layers().metrics.snapshot(layers())


@app.post("/desk/canary")
async def desk_canary(body: dict):
    """Start a canary: {"canary": "v6", "percent": 5}. Cached answers are per version, so nothing to clear."""
    release.start_canary(layers().store, prompts.STABLE, body["canary"], int(body.get("percent", 5)))
    layers().events.clear()
    return layers().store.hgetall(release.FLAG)


@app.get("/desk/source/{section_id:path}")
async def desk_source(section_id: str):
    """One policy section, so the page can open a source when the traveller clicks it."""
    section = llm_evals.sections().get(section_id)
    if section is None:
        from fastapi import HTTPException
        raise HTTPException(404, f"no section {section_id}")
    return {"id": section_id, "title": llm_evals.titles()[section_id.split("#")[0]],
            "heading": section.heading, "text": section.text}


# the page: plain HTML + JS in static/, mounted last so every API route above wins
from fastapi.staticfiles import StaticFiles  # noqa: E402

app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="page")

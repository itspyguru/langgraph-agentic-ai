"""ep24: observability. For every request: what it cost, how many tokens, how long it took (p50 / p95), what the
agent did on the way, and what the user thought of the answer.

1. By hand: a LangChain callback that turns one agent run into a tree of OpenTelemetry spans (the request, each
   model call, each tool call) and adds up tokens and dollars per request. p50 / p95 by hand.
2. Where the spans go is one line: kept in memory (tests, and the tables below), printed to the console, or sent
   over OTLP/HTTP to Langfuse Cloud's OpenTelemetry endpoint. We write the exporter ourselves first.
3. Then the one-line version: Langfuse's own `CallbackHandler`, and `create_score()` for the user's thumbs.

Langfuse needs LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY and LANGFUSE_HOST in .env. Without them everything still
runs: the spans stay in memory or go to the console, and nothing touches the network. Keys are never printed."""
import base64
import json
import os
import time
from dataclasses import dataclass, field

from dotenv import load_dotenv
from langchain_core.callbacks import BaseCallbackHandler
from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Status, StatusCode

import llm
from bulkhead import percentile

load_dotenv()
SERVICE = "yatradesk"
MAX_TEXT = 2000           # characters of input/output kept on a span: enough to debug, not a copy of everything


def langfuse_host():
    return (os.environ.get("LANGFUSE_HOST") or os.environ.get("LANGFUSE_BASE_URL") or "").rstrip("/")


def langfuse_configured():
    """True only if all three are set. The values themselves are never printed or logged."""
    return bool(os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY") and langfuse_host())


def langfuse_endpoint():
    return langfuse_host() + "/api/public/otel/v1/traces"


def langfuse_headers():
    """Basic auth: base64 of "public_key:secret_key". Built here, sent in a header, never printed."""
    pair = os.environ["LANGFUSE_PUBLIC_KEY"] + ":" + os.environ["LANGFUSE_SECRET_KEY"]
    return {"Authorization": "Basic " + base64.b64encode(pair.encode()).decode()}


def langfuse_exporter():
    """OTLP over HTTP to Langfuse, by hand: one endpoint and one header. Nothing Langfuse-specific."""
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    return OTLPSpanExporter(endpoint=langfuse_endpoint(), headers=langfuse_headers(), timeout=10)


def make_provider(export="memory"):
    """export: 'memory' (kept for us to read), 'console' (printed), 'langfuse' (OTLP to Langfuse Cloud).
    Returns the provider and the in-memory exporter, which every provider gets, so we can always count spans."""
    memory = InMemorySpanExporter()
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    provider.add_span_processor(SimpleSpanProcessor(memory))
    if export == "console":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    if export == "langfuse":
        if not langfuse_configured():
            raise SystemExit("Langfuse keys are not in .env yet (LANGFUSE_PUBLIC_KEY, LANGFUSE_SECRET_KEY, LANGFUSE_HOST)")
        provider.add_span_processor(BatchSpanProcessor(langfuse_exporter()))
    return provider, memory


@dataclass
class Request:
    """One request, the way we want to see it afterwards."""

    trace_id: str
    name: str
    user: str
    seconds: float = 0.0
    model_calls: int = 0
    tool_calls: list = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    cost: float = 0.0
    error: str | None = None
    output: str = ""
    feedback: float | None = None


def clip(value):
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    return text[:MAX_TEXT]


def message_text(messages):
    """The last human message of a model call's input, for the span."""
    for batch in messages:
        for message in reversed(batch):
            if message.type == "human":
                return clip(message.content)
    return ""


class TraceRecorder(BaseCallbackHandler):
    """LangChain callbacks -> OpenTelemetry spans. Only three kinds of span: the request (the root run), each model
    call and each tool call. The graph's own steps (middleware hooks, routers) are folded into their parent, so a
    booking is about 14 spans, not 60: that is what a hosted trace store bills by."""

    def __init__(self, tracer, name, user, session=None):
        self.tracer = tracer
        self.name = name
        self.user = user
        self.session = session
        self.spans = {}           # run id -> the span we opened for it
        self.owner = {}           # run id -> the nearest run above it that has a span
        self.started = {}
        self.request = None
        self.root = None

    def parent_span(self, parent_run_id):
        owner = self.owner.get(parent_run_id)
        return self.spans.get(owner)

    def open(self, run_id, parent_run_id, name, attributes):
        parent = self.parent_span(parent_run_id)
        context = trace.set_span_in_context(parent) if parent is not None else None
        span = self.tracer.start_span(name, context=context, attributes=attributes)
        self.spans[run_id] = span
        self.owner[run_id] = run_id
        self.started[run_id] = time.perf_counter()
        return span

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, **kwargs):
        if parent_run_id is not None:
            self.owner[run_id] = self.owner.get(parent_run_id)
            return
        attributes = {"langfuse.trace.name": self.name, "user.id": self.user, "langfuse.observation.type": "agent",
                      "langfuse.observation.input": clip(inputs)}
        if self.session:
            attributes["session.id"] = self.session
        span = self.open(run_id, None, self.name, attributes)
        self.root = run_id
        self.request = Request(trace_id=format(span.get_span_context().trace_id, "032x"), name=self.name,
                               user=self.user)

    def on_chain_end(self, outputs, *, run_id, **kwargs):
        if run_id == self.root:
            self.finish(outputs)

    def on_chain_error(self, error, *, run_id, **kwargs):
        if run_id == self.root:
            self.request.error = type(error).__name__
            self.spans[run_id].set_status(Status(StatusCode.ERROR, str(error)[:200]))
            self.finish(None)

    def finish(self, outputs):
        span = self.spans[self.root]
        self.request.seconds = time.perf_counter() - self.started[self.root]
        if outputs is not None:
            self.request.output = clip(final_text(outputs))
        span.set_attribute("langfuse.observation.output", self.request.output)
        span.set_attribute("yatradesk.cost_usd", self.request.cost)
        span.set_attribute("yatradesk.tokens", self.request.tokens_in + self.request.tokens_out)
        span.end()

    def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, **kwargs):
        self.open(run_id, parent_run_id, "model", {
            "langfuse.observation.type": "generation",
            "gen_ai.operation.name": "chat",
            "gen_ai.request.model": llm.MODEL,
            "langfuse.observation.model.name": llm.MODEL,
            "langfuse.observation.input": message_text(messages),
        })

    def on_llm_end(self, response, *, run_id, **kwargs):
        span = self.spans.get(run_id)
        if span is None:
            return
        tokens_in = 0
        tokens_out = 0
        text = ""
        for generations in response.generations:
            for generation in generations:
                usage = getattr(generation.message, "usage_metadata", None) or {}
                tokens_in += usage.get("input_tokens", 0)
                tokens_out += usage.get("output_tokens", 0)
                text = clip(generation.message.content or str(getattr(generation.message, "tool_calls", "")))
        cost = tokens_in * llm.PRICE_IN + tokens_out * llm.PRICE_OUT
        span.set_attribute("gen_ai.usage.input_tokens", tokens_in)
        span.set_attribute("gen_ai.usage.output_tokens", tokens_out)
        span.set_attribute("langfuse.observation.usage_details", json.dumps({"input": tokens_in, "output": tokens_out}))
        span.set_attribute("langfuse.observation.cost_details", json.dumps({"total": cost}))
        span.set_attribute("langfuse.observation.output", text)
        span.end()
        if self.request is not None:
            self.request.model_calls += 1
            self.request.tokens_in += tokens_in
            self.request.tokens_out += tokens_out
            self.request.cost += cost

    def on_llm_error(self, error, *, run_id, **kwargs):
        span = self.spans.get(run_id)
        if span is not None:
            span.set_status(Status(StatusCode.ERROR, str(error)[:200]))
            span.end()

    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, **kwargs):
        name = (serialized or {}).get("name") or kwargs.get("name") or "tool"
        self.open(run_id, parent_run_id, name, {"langfuse.observation.type": "tool",
                                                "langfuse.observation.input": clip(input_str)})
        if self.request is not None:
            self.request.tool_calls.append(name)

    def on_tool_end(self, output, *, run_id, **kwargs):
        span = self.spans.get(run_id)
        if span is not None:
            span.set_attribute("langfuse.observation.output", clip(getattr(output, "content", output)))
            span.end()

    def on_tool_error(self, error, *, run_id, **kwargs):
        span = self.spans.get(run_id)
        if span is not None:
            span.set_status(Status(StatusCode.ERROR, str(error)[:200]))
            span.end()


def final_text(outputs):
    """The agent's last word: the structured answer if there is one, else the last message."""
    if isinstance(outputs, dict):
        if outputs.get("structured_response") is not None:
            return outputs["structured_response"].model_dump()
        messages = outputs.get("messages") or []
        if messages:
            return messages[-1].content
    return outputs


def summary(requests):
    """The numbers we want on one screen, worked out by hand."""
    seconds = [request.seconds for request in requests]
    costs = [request.cost for request in requests]
    rated = [request.feedback for request in requests if request.feedback is not None]
    return {
        "requests": len(requests),
        "errors": sum(1 for request in requests if request.error),
        "cost_total": sum(costs),
        "cost_per_request": sum(costs) / len(costs) if costs else 0.0,
        "cost_p95": percentile(costs, 0.95),
        "tokens_per_request": sum(r.tokens_in + r.tokens_out for r in requests) / len(requests) if requests else 0,
        "model_calls_per_request": sum(r.model_calls for r in requests) / len(requests) if requests else 0,
        "p50_seconds": percentile(seconds, 0.50),
        "p95_seconds": percentile(seconds, 0.95),
        "thumbs_up": sum(1 for value in rated if value >= 1),
        "rated": len(rated),
    }


def thumbs(result):
    """A stand-in for the traveller's thumbs: up if the agent finished the job (booked, or said clearly why not),
    down if it stopped, gave no answer, or left the traveller with a question. Real users click a button."""
    if result is None:
        return 0
    return 1 if result.status in ("booked", "refused", "no_flights", "needs_approval") else 0


def run_traced(agent, text, tracer, name, user, session=None, extra_callbacks=()):
    """One agent run with our recorder on it. Returns the final state and the Request."""
    recorder = TraceRecorder(tracer, name, user, session)
    config = {"callbacks": [recorder, *extra_callbacks], "recursion_limit": 100}
    state = None
    try:
        state = agent.invoke({"messages": [("user", text)]}, config=config)
    except Exception as error:   # the span already says ERROR; the table should too, and the run goes on
        if recorder.request is None:
            raise
        recorder.request.error = recorder.request.error or type(error).__name__
    return state, recorder.request


def langfuse_client(**kwargs):
    """Langfuse's SDK (v5, built on OpenTelemetry). Reads the three values from the environment."""
    from langfuse import Langfuse
    return Langfuse(host=langfuse_host() or None, **kwargs)


def send_feedback(client, request, comment=None):
    """The user's thumbs, attached to the trace. One score = one Langfuse unit."""
    client.create_score(name="user_feedback", value=float(request.feedback), trace_id=request.trace_id,
                        data_type="BOOLEAN", comment=comment)


def check_cloud():
    """ep24 check-cloud: are the keys right, and does one trace with one score arrive? About 3 units."""
    if not langfuse_configured():
        return {"configured": False}
    client = langfuse_client()
    ok = client.auth_check()
    result = {"configured": True, "auth": ok, "host": langfuse_host()}
    if not ok:
        return result
    with client.start_as_current_observation(name="check-cloud", as_type="span", input={"ping": 1}) as span:
        span.update(output={"pong": 1})
        trace_id = client.get_current_trace_id()
    client.create_score(name="user_feedback", value=1.0, trace_id=trace_id, data_type="BOOLEAN",
                        comment="ep24 check-cloud")
    client.flush()
    result["trace_id"] = trace_id
    result["trace_url"] = client.get_trace_url(trace_id=trace_id)
    return result

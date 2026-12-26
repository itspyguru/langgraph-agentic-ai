"""ep24: spans per request, tokens and dollars added up, p95 by hand, and no network without Langfuse keys."""
import base64
import json

import pytest
from langchain.agents import create_agent

import observability
import tools
from fake_llm import ScriptedModel, tool_call
from observability import Request, TraceRecorder, make_provider, summary


@pytest.fixture
def no_langfuse(monkeypatch):
    for name in ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_HOST", "LANGFUSE_BASE_URL"]:
        monkeypatch.delenv(name, raising=False)


def scripted_agent():
    model = ScriptedModel(replies=[tool_call("get_traveller", {"traveller_id": "TR-05"}),
                                   tool_call("search_flights", {"origin": "MAA", "dest": "GOI", "date": "2027-02-09"},
                                             "call-2"),
                                   "Found 3 flights for Kavya."])
    return create_agent(model=model, tools=[tools.TOOLS["get_traveller"], tools.TOOLS["search_flights"]])


def test_one_request_is_one_trace_of_model_and_tool_spans(no_langfuse):
    provider, memory = make_provider("memory")
    tracer = provider.get_tracer("test")
    state, request = observability.run_traced(scripted_agent(), "Kavya to Goa", tracer, "booking", "TR-05")
    spans = memory.get_finished_spans()
    names = [span.name for span in spans]
    assert names.count("model") == 3
    assert "get_traveller" in names and "search_flights" in names
    assert len(spans) == 6                                  # root + 3 model + 2 tools: graph steps folded in
    assert len({span.context.trace_id for span in spans}) == 1
    root = [span for span in spans if span.parent is None]
    assert len(root) == 1 and root[0].name == "booking"
    assert root[0].attributes["user.id"] == "TR-05"
    assert request.trace_id == format(root[0].context.trace_id, "032x")
    model_span = [span for span in spans if span.name == "model"][0]
    assert model_span.attributes["gen_ai.usage.input_tokens"] == 100
    assert json.loads(model_span.attributes["langfuse.observation.cost_details"])["total"] == pytest.approx(2e-5)
    assert request.model_calls == 3
    assert request.tokens_in == 300 and request.tokens_out == 60
    assert request.cost == pytest.approx(3 * (100 * 0.10 + 20 * 0.50) / 1e6)
    assert request.tool_calls == ["get_traveller", "search_flights"]
    assert "Found 3 flights" in request.output


def test_summary_p95_and_cost_per_request():
    requests = [Request(trace_id=str(n), name="x", user="u", seconds=float(n), cost=0.001 * n) for n in range(1, 21)]
    requests[0].feedback = 1
    requests[1].feedback = 0
    numbers = summary(requests)
    assert numbers["p50_seconds"] == 11.0
    assert numbers["p95_seconds"] == 20.0
    assert numbers["cost_per_request"] == pytest.approx(0.0105)
    assert numbers["thumbs_up"] == 1 and numbers["rated"] == 2


def test_without_keys_langfuse_is_off_and_nothing_is_sent(no_langfuse):
    assert not observability.langfuse_configured()
    assert observability.check_cloud() == {"configured": False}
    with pytest.raises(SystemExit):
        make_provider("langfuse")


def test_exporter_uses_basic_auth_and_never_prints_the_key(monkeypatch, capsys):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-secret")
    monkeypatch.setenv("LANGFUSE_HOST", "https://cloud.langfuse.com/")
    assert observability.langfuse_endpoint() == "https://cloud.langfuse.com/api/public/otel/v1/traces"
    header = observability.langfuse_headers()["Authorization"]
    assert base64.b64decode(header.removeprefix("Basic ")).decode() == "pk-lf-test:sk-lf-secret"
    observability.langfuse_exporter()
    assert "sk-lf-secret" not in capsys.readouterr().out


def test_langfuse_callback_handler_offline(no_langfuse):
    """The one-line version, with Langfuse's exporter swapped for an in-memory one: no network."""
    from langfuse import Langfuse
    from langfuse.langchain import CallbackHandler
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    exported = InMemorySpanExporter()
    client = Langfuse(public_key="pk-lf-offline", secret_key="sk-lf-offline", base_url="http://127.0.0.1:9",
                      span_exporter=exported, flush_at=1)
    handler = CallbackHandler(public_key="pk-lf-offline")
    scripted_agent().invoke({"messages": [("user", "Kavya to Goa")]}, config={"callbacks": [handler]})
    client.flush()
    spans = exported.get_finished_spans()
    kinds = [span.attributes.get("langfuse.observation.type") for span in spans]
    assert kinds.count("generation") == 3 and kinds.count("tool") == 2
    assert len(spans) == 11              # every graph node is a span too: 11 units, where our recorder sends 6
    assert handler.last_trace_id is not None
    client.shutdown()


def test_thumbs_stand_in():
    class Result:
        status = "booked"
    assert observability.thumbs(Result()) == 1
    Result.status = "needs_choice"
    assert observability.thumbs(Result()) == 0
    assert observability.thumbs(None) == 0


def test_recorder_marks_a_failed_run():
    provider, memory = make_provider("memory")
    recorder = TraceRecorder(provider.get_tracer("t"), "booking", "TR-01")
    import uuid
    run = uuid.uuid4()
    recorder.on_chain_start({}, {"messages": []}, run_id=run)
    recorder.on_chain_error(RuntimeError("boom"), run_id=run)
    span = memory.get_finished_spans()[0]
    assert recorder.request.error == "RuntimeError"
    assert span.status.status_code.name == "ERROR"

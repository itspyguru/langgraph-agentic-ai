"""ep18, the LangGraph way, after the gateway by hand.

1. Inside a graph: a node can have its own `timeout=` (async nodes only), `retry_policy=` and
   `error_handler=`. The error handler runs after the last retry fails, gets a `NodeError`, and returns a
   `Command` that sends the run somewhere else: model A -> model B -> a polite refusal.
2. Inside create_agent: `ModelRetryMiddleware` and `ModelFallbackMiddleware`, one line each. Their order in
   the list decides whether model B is retried too."""
import operator
from typing import Annotated, TypedDict

import httpx
from langchain.agents import create_agent
from langchain.agents.middleware import ModelFallbackMiddleware, ModelRetryMiddleware
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.errors import NodeError
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, TimeoutPolicy

from gateway import REFUSAL


class AskState(TypedDict):
    question: str
    answer: str
    served_by: str
    errors: Annotated[list, operator.add]


def build_graph(provider_a, provider_b, timeout=1.0, attempts=3):
    """model_a -> END, but when model_a still fails after its retries, its error handler sends the run to
    model_b. When model_b fails too, its handler ends the run with the refusal."""

    async def model_a(state: AskState):
        reply = await provider_a.complete([{"role": "user", "content": state["question"]}])
        return {"answer": reply.text, "served_by": provider_a.name}

    async def model_b(state: AskState):
        reply = await provider_b.complete([{"role": "user", "content": state["question"]}])
        return {"answer": reply.text, "served_by": provider_b.name}

    def try_model_b(state: AskState, error: NodeError):
        return Command(goto="model_b", update={"errors": [f"{error.node}: {type(error.error).__name__}: {error.error}"]})

    def refuse(state: AskState, error: NodeError):
        return Command(goto=END, update={"answer": REFUSAL, "served_by": "refusal",
                                         "errors": [f"{error.node}: {type(error.error).__name__}: {error.error}"]})

    retry = RetryPolicy(max_attempts=attempts, initial_interval=0.1, backoff_factor=2.0, jitter=True)
    builder = StateGraph(AskState)
    builder.add_node("model_a", model_a, timeout=TimeoutPolicy(run_timeout=timeout), retry_policy=retry,
                     error_handler=try_model_b, destinations=("model_b",))
    builder.add_node("model_b", model_b, timeout=TimeoutPolicy(run_timeout=timeout), retry_policy=retry,
                     error_handler=refuse)
    builder.add_edge(START, "model_a")
    builder.add_edge("model_a", END)
    builder.add_edge("model_b", END)
    return builder.compile()


class FlakyModel(BaseChatModel):
    """A chat model that raises `error` for its first `fails` calls (all of them if fails is -1), then answers."""

    name: str = "flaky"
    fails: int = -1
    error: str = "500 internal error"
    calls: int = 0

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.calls += 1
        if self.fails < 0 or self.calls <= self.fails:
            raise RuntimeError(f"{self.name}: {self.error}")
        reply = AIMessage(content=f"answer from {self.name}")
        reply.usage_metadata = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}
        return ChatResult(generations=[ChatGeneration(message=reply)])

    @property
    def _llm_type(self):
        return "flaky"


def middleware_agent(model_a, model_b, order="fallback-outside", retries=2, delay=0.1):
    """The same chain with the built-ins. The first middleware in the list is the outermost.
    fallback-outside: Fallback(Retry(model)) -> A is retried, then B is retried.
    retry-outside:    Retry(Fallback(model)) -> A once, B once, and the whole pair retried."""
    retry = ModelRetryMiddleware(max_retries=retries, initial_delay=delay, jitter=True, on_failure="error")
    fallback = ModelFallbackMiddleware(model_b)
    middleware = [fallback, retry] if order == "fallback-outside" else [retry, fallback]
    return create_agent(model=model_a, tools=[], middleware=middleware)


class RequestCounter:
    """httpx event hook: counts the HTTP requests a LangChain model really sends (hidden SDK retries too)."""

    def __init__(self):
        self.requests = 0

    def __call__(self, request):
        self.requests += 1

    def client(self):
        return httpx.Client(event_hooks={"request": [self]})

"""ep03: the ReAct loop with LangChain's create_agent, stop conditions, and output we can trust.

ReAct = the model Reasons, Acts (calls a tool), reads the result, and repeats until it is done.
1. Stop conditions: first built by hand as middleware, then the built-in ModelCallLimit/ToolCallLimit.
2. Output validation: the final answer must be a BookingResult (Pydantic). By hand: ask for JSON,
   validate it, send the errors back, retry. Then the one-line version: response_format=ToolStrategy(...)."""
import json
from typing import Literal

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import (
    ModelCallLimitMiddleware,
    ToolCallLimitMiddleware,
    before_model,
    wrap_tool_call,
)
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphRecursionError
from pydantic import BaseModel, Field, ValidationError, model_validator

import llm
import tools
from agent_plain import SYSTEM

MAX_MODEL_CALLS = 10    # a whole booking needs about 7 model calls (6 + the structured answer)
MAX_SEARCHES = 3        # searching more dates than this means the agent is wandering


class BookingResult(BaseModel):
    """The agent's final answer, in a shape the rest of our code can read."""

    status: Literal["booked", "needs_choice", "refused", "no_flights", "needs_approval", "stopped"]
    traveller_id: str
    flight_id: str | None = None
    fare_class: Literal["saver", "flexi", "business"] | None = None
    price: int | None = Field(default=None, description="the fare in rupees, from search_flights")
    payment_id: str | None = None
    policy_ids: list[str] = Field(default_factory=list, description="policies that decided it, like P-01")
    message: str = Field(max_length=300, description="one short paragraph for the traveller")

    @model_validator(mode="after")
    def matches_our_records(self):
        """Never trust the model's numbers: check them against the real data."""
        if self.status == "booked":
            if self.payment_id not in tools.PAYMENTS:
                raise ValueError(f"payment_id {self.payment_id!r} is not a payment we made")
        if self.flight_id is not None:
            flight = tools.FLIGHTS.get(self.flight_id)
            if flight is None:
                raise ValueError(f"flight {self.flight_id!r} does not exist")
            if self.fare_class is not None and self.price is not None:
                real_price = flight["fares"][self.fare_class]["price"]
                if self.price != real_price:
                    raise ValueError(f"price {self.price} is wrong, {self.flight_id} {self.fare_class} is {real_price}")
        return self


def model_calls_since_user(messages):
    """How many times the model has answered since the user's last message."""
    count = 0
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if isinstance(message, AIMessage):
            count += 1
    return count


@before_model(can_jump_to=["end"])
def stop_runaway_model(state: AgentState, runtime):
    """Our own model-call limit: runs before every model call."""
    if model_calls_since_user(state["messages"]) >= MAX_MODEL_CALLS:
        stop = AIMessage(content=f"Stopped: {MAX_MODEL_CALLS} model calls without finishing.")
        return {"jump_to": "end", "messages": [stop]}
    return None


def searches_before(messages, this_call_id):
    """How many search_flights calls the model asked for before this one."""
    count = 0
    for message in messages:
        for call in getattr(message, "tool_calls", None) or []:
            if call["id"] == this_call_id:
                return count
            if call["name"] == "search_flights":
                count += 1
    return count


@wrap_tool_call
def limit_searches(request, handler):
    """Our own tool-call limit: runs around every tool call."""
    if request.tool_call["name"] == "search_flights":
        if searches_before(request.state["messages"], request.tool_call["id"]) >= MAX_SEARCHES:
            return ToolMessage(
                content=f"Search limit reached ({MAX_SEARCHES}). Do not search again, answer with what you have.",
                tool_call_id=request.tool_call["id"],
            )
    return handler(request)


def limits(kind):
    if kind == "hand":
        return [stop_runaway_model, limit_searches]
    if kind == "middleware":
        return [
            ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS, exit_behavior="end"),
            ToolCallLimitMiddleware(tool_name="search_flights", run_limit=MAX_SEARCHES),
        ]
    return []


def build_agent(limit_kind="middleware", output="tool", model=None, system_prompt=SYSTEM):
    """output='tool': ToolStrategy validates and retries for us. output='hand': we do it (see finish_by_hand).
    system_prompt: ep26 passes a version with two rules its eval found missing."""
    response_format = None
    if output == "tool":
        response_format = ToolStrategy(BookingResult)   # handle_errors=True: invalid -> error sent back -> retry
    return create_agent(
        model=model or llm.make_model(),
        tools=list(tools.TOOLS.values()),
        system_prompt=system_prompt,
        middleware=limits(limit_kind),
        response_format=response_format,
    )


REPAIR_TRIES = 2
# LangGraph's own last-resort stop counts every node it runs, and each middleware hook is a node:
# with both limits on, one model -> tools loop is 5 steps. So keep it well above our own limits.
RECURSION_LIMIT = 100


def finish_by_hand(model, messages, config):
    """Ask for the result as JSON, validate it with Pydantic, and on failure send the errors back.
    Returns the BookingResult and how many repairs it took."""
    schema = json.dumps(BookingResult.model_json_schema())
    ask = HumanMessage(content=f"Now give the result as JSON only, no prose, matching this schema:\n{schema}")
    messages = messages + [ask]
    for attempt in range(REPAIR_TRIES + 1):
        reply = model.invoke(messages, config=config)
        text = reply.content.strip().removeprefix("```json").removesuffix("```").strip()
        try:
            return BookingResult.model_validate_json(text), attempt
        except ValidationError as error:
            print(f"   invalid output (try {attempt + 1}): {error.errors()[0]['msg']}")
            messages = messages + [reply, HumanMessage(content=f"That failed validation:\n{error}\nFix it. JSON only.")]
    raise ValueError(f"no valid BookingResult after {REPAIR_TRIES} repairs")


def was_stopped(messages):
    """True if a limit ended the run: ours says 'Stopped:', the built-in one 'Model call limits exceeded'."""
    last = messages[-1].content
    return last.startswith("Stopped:") or last.startswith("Model call limits exceeded")


def run(request, limit_kind="middleware", output="tool", model=None):
    meter = llm.CostMeter()
    config = {"callbacks": [meter], "recursion_limit": RECURSION_LIMIT}
    agent = build_agent(limit_kind, output, model)
    state = None
    hit_recursion_limit = False
    try:
        for state in agent.stream({"messages": [("user", request)]}, config=config, stream_mode="values"):
            pass   # keep the latest state, so we still have it if the run blows up
    except GraphRecursionError:
        hit_recursion_limit = True   # LangGraph's own last-resort stop: too many steps in one run

    repairs = 0
    if hit_recursion_limit:
        result = None
    elif output == "tool":
        result = state.get("structured_response")
    elif was_stopped(state["messages"]):
        result = None
    else:
        result, repairs = finish_by_hand(model or llm.make_model(), state["messages"], config)
    tool_calls = []
    for message in state["messages"]:
        for call in getattr(message, "tool_calls", None) or []:
            tool_calls.append(call["name"])
    stopped = None
    if hit_recursion_limit:
        stopped = "recursion_limit"
    elif was_stopped(state["messages"]):
        stopped = "model_call_limit"
    return {"result": result, "stopped": stopped, "state": state, "meter": meter, "tool_calls": tool_calls, "repairs": repairs}

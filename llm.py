"""Talking to the model: Claude Haiku 5.5 through OpenRouter.
chat() is the plain OpenAI-SDK call we use from scratch in ep01.
make_model() is the same model as a LangChain chat model, for LangGraph.
CostMeter adds up tokens and dollars for every model call in a run."""
import os
import time

from dotenv import load_dotenv
from langchain_core.callbacks import BaseCallbackHandler
from langchain_openai import ChatOpenAI
from openai import OpenAI, omit

load_dotenv()
MODEL = "anthropic/claude-haiku-5.5"
BASE_URL = "https://openrouter.ai/api/v1"
PRICE_IN = 0.10 / 1_000_000    # dollars per input token
PRICE_OUT = 0.50 / 1_000_000   # dollars per output token
API_KEY = os.getenv("OPENROUTER_API_KEY") or "no-key-set"   # so imports and tests work without a key

client = OpenAI(base_url=BASE_URL, api_key=API_KEY)


def chat(messages, tools=None, reasoning=True):
    """Send the conversation, get back the model's message plus what the call cost us.
    reasoning=False (ep12): Haiku 5.5 thinks before it answers, and those hidden tokens count against
    max_tokens and are billed. For a plain extraction job, turn the thinking off."""
    start = time.perf_counter()
    extra = None
    if not reasoning:
        extra = {"reasoning": {"enabled": False}}   # OpenRouter's switch for the model's thinking
    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        tools=tools or omit,   # omit = don't send the field at all
        max_tokens=1500,
        extra_body=extra,
    )
    usage = response.usage
    stats = {
        "seconds": time.perf_counter() - start,
        "tokens_in": usage.prompt_tokens,
        "tokens_out": usage.completion_tokens,
        "cost": usage.prompt_tokens * PRICE_IN + usage.completion_tokens * PRICE_OUT,
        "finish_reason": response.choices[0].finish_reason,   # "length" = cut off at max_tokens
    }
    return response.choices[0].message, stats


def make_model():
    """The same Haiku 5.5, wrapped as a LangChain chat model."""
    return ChatOpenAI(model=MODEL, base_url=BASE_URL, api_key=API_KEY, max_tokens=1500,
                      stream_usage=True)   # streamed replies still report their tokens (ep05)


class CostMeter(BaseCallbackHandler):
    """Counts every model call LangChain makes in a run, and what it cost."""

    def __init__(self):
        self.calls = 0
        self.tokens_in = 0
        self.tokens_out = 0

    def on_llm_end(self, response, **kwargs):
        for generations in response.generations:
            for generation in generations:
                usage = getattr(generation.message, "usage_metadata", None) or {}
                self.calls += 1
                self.tokens_in += usage.get("input_tokens", 0)
                self.tokens_out += usage.get("output_tokens", 0)

    @property
    def cost(self):
        return self.tokens_in * PRICE_IN + self.tokens_out * PRICE_OUT

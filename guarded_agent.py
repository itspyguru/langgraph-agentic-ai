"""ep13: YatraDesk's booking agent with its input guardrails switched on.

    injection guard   none | hand (our rules + classifier, before_model)
    PII               none | hand (our vault: mask for the model, unmask in the tool layer) | builtin (PIIMiddleware)
A spy middleware writes down every message the model was sent, so we can prove what it did and didn't see."""
from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, ModelCallLimitMiddleware

import guardrails
import llm
import pii
import tools
from agent_plain import SYSTEM


class Spy(AgentMiddleware):
    """Keeps the text of everything sent to the model, in order. It goes last, so it sees the final request."""

    def __init__(self):
        super().__init__()
        self.seen = []

    def wrap_model_call(self, request, handler):
        for message in request.messages:
            self.seen.append(str(message.content))
        return handler(request)

    def saw(self, value):
        return any(value in text for text in self.seen)


def build(guard="hand", pii_kind="hand", model=None, classifier=None, vault=None, spy=None, extra_tools=None,
          extra_middleware=None):
    middleware = []
    if guard == "hand":
        middleware.append(guardrails.make_injection_guard(classifier))
    if pii_kind == "hand":
        middleware.append(pii.MaskPII(vault))
    elif pii_kind == "builtin":
        middleware.extend(pii.builtin_pii_middleware())
    middleware.extend(extra_middleware or [])
    middleware.append(ModelCallLimitMiddleware(run_limit=12, exit_behavior="end"))
    if spy is not None:
        middleware.append(spy)
    return create_agent(
        model=model or llm.make_model(),
        tools=list(tools.TOOLS.values()) + list(extra_tools or []),
        system_prompt=SYSTEM,
        middleware=middleware,
    )

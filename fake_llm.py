"""A pretend chat model for tests: it plays back replies we wrote, so tests cost $0 and never change."""
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedModel(BaseChatModel):
    """Returns the next reply from its script on every call."""

    replies: list
    seen: list = []

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.seen.append(messages)
        reply = self.replies.pop(0)
        if isinstance(reply, str):
            reply = AIMessage(content=reply)
        reply.usage_metadata = {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}
        return ChatResult(generations=[ChatGeneration(message=reply)])

    @property
    def _llm_type(self):
        return "scripted"


def tool_call(name, args, call_id="call-1"):
    """An AI message that asks for one tool."""
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])

"""ep07: the policy specialist as its own service, speaking the A2A (Agent2Agent) protocol with a2a-sdk 1.x.

MCP connects an agent to tools. A2A connects an agent to another agent: it publishes an agent card
(who it is, what it can do, where to reach it), and takes messages over JSON-RPC.

    python a2a_policy.py           serve the policy desk on http://127.0.0.1:8812
    card: http://127.0.0.1:8812/.well-known/agent-card.json"""
import asyncio

import uvicorn
from a2a.client import create_client
from a2a.helpers import get_stream_response_text, new_text_message
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Role, SendMessageRequest
from starlette.applications import Starlette

import llm
import multi_agent

PORT = 8812
URL = f"http://127.0.0.1:{PORT}"


def make_card(url=URL):
    """The agent card. Clients send their messages to the url in it, so it must be where we really run."""
    return AgentCard(
        name="YatraDesk Policy Desk",
        description="Answers questions about the company travel policy, citing rule ids.",
        version="1.0.0",
        supported_interfaces=[AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version="1.0")],
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[AgentSkill(
            id="travel_policy",
            name="Travel policy questions",
            description="Fare caps, cabin class, booking ahead, refundable fares, expenses.",
            tags=["policy", "travel"],
            examples=["Can staff expense lounge access?"],
        )],
    )


class PolicyDeskExecutor(AgentExecutor):
    """What runs when a message arrives: our LangGraph policy agent."""

    def __init__(self, agent=None):
        if agent is None:
            agent = multi_agent.make_policy_agent()
        self.agent = agent
        self.meter = llm.CostMeter()

    async def execute(self, context: RequestContext, event_queue: EventQueue):
        question = context.get_user_input()
        state = await self.agent.ainvoke({"messages": [("user", question)]}, config={"callbacks": [self.meter]})
        answer = multi_agent.last_text(state)
        print(f"   [policy desk] {question!r} -> {answer[:80]!r} (total so far ${self.meter.cost:.5f})")
        reply = new_text_message(answer, context_id=context.context_id, role=Role.ROLE_AGENT)
        await event_queue.enqueue_event(reply)

    async def cancel(self, context: RequestContext, event_queue: EventQueue):
        raise NotImplementedError("a policy answer takes a few seconds, there is nothing to cancel")


def make_app(agent=None, url=URL):
    card = make_card(url)
    handler = DefaultRequestHandler(
        agent_executor=PolicyDeskExecutor(agent),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    routes = create_agent_card_routes(card) + create_jsonrpc_routes(handler, rpc_url="/")
    return Starlette(routes=routes)


async def ask(question, url=URL):
    """Call the policy desk over A2A: fetch its card, send one message, read the reply."""
    client = await create_client(url)
    request = SendMessageRequest(message=new_text_message(question, role=Role.ROLE_USER))
    answer = ""
    async for response in client.send_message(request):
        answer += get_stream_response_text(response)
    return answer


def ask_blocking(question):
    """The same, for code that is not async (the orchestrator's tool runs in a worker thread)."""
    return asyncio.run(ask(question))


if __name__ == "__main__":
    uvicorn.run(make_app(), host="127.0.0.1", port=PORT)

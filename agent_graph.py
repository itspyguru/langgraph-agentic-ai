"""ep01, part 2: the same agent in LangGraph. The loop becomes a graph:
model -> (tool calls?) -> tools -> model ... -> end."""
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

import llm
from agent_plain import SYSTEM
from tools import TOOLS

tools = list(TOOLS.values())
model = llm.make_model().bind_tools(tools)   # LangChain writes the JSON schemas from our docstrings


def call_model(state: MessagesState):
    reply = model.invoke([("system", SYSTEM)] + state["messages"])
    return {"messages": [reply]}


builder = StateGraph(MessagesState)
builder.add_node("model", call_model)
builder.add_node("tools", ToolNode(tools))
builder.add_edge(START, "model")
builder.add_conditional_edges("model", tools_condition)   # tool calls -> "tools", none -> END
builder.add_edge("tools", "model")
graph = builder.compile()


def run(request):
    meter = llm.CostMeter()
    result = graph.invoke(
        {"messages": [("user", request)]},
        config={"callbacks": [meter], "recursion_limit": 25},
    )
    tool_calls = []
    for message in result["messages"]:
        for call in getattr(message, "tool_calls", None) or []:
            tool_calls.append(call["name"])
    totals = {"model_calls": meter.calls, "tool_calls": tool_calls, "cost": meter.cost}
    return result["messages"][-1].content, totals

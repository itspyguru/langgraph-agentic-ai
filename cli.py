"""YatraDesk demos, one command per episode.

    python cli.py trips                     list the sample trip requests
    python cli.py ep01 T-01 --mode plain    the agent loop in plain Python
    python cli.py ep01 T-01 --mode graph    the same agent in LangGraph
    python cli.py ep02 T-01 T-06            the booking as a graph we wire by hand
    python cli.py draw                      save the ep02 graph as docs/ep02-graph.mmd (+ .png)
    python cli.py ep03 T-08 --limits hand   ReAct with create_agent, stop conditions, validated output
    docker compose up -d postgres           (ep04 on: Postgres for memory)
    python cli.py ep04 demo                 memory in a thread, preferences across threads
    python cli.py ep04 chat t1 TR-02 "hi"   one turn in thread t1 (run it again: it remembers)
    python cli.py ep04 long --compaction hand   a long chat that gets compacted
"""
import argparse
import time
from pathlib import Path

import budget
from tools import SEED

TRIPS = {trip["id"]: trip for trip in SEED["trips"]}


def show_trips(args):
    for trip in TRIPS.values():
        print(f"{trip['id']}  {trip['text']}")


def ep01(args):
    if args.mode == "plain":
        import agent_plain as agent
    else:
        import agent_graph as agent
    for trip_id in args.trips:
        print(f"\n== {trip_id} ({args.mode}): {TRIPS[trip_id]['text']}")
        start = time.perf_counter()
        reply, totals = agent.run(TRIPS[trip_id]["text"])
        seconds = time.perf_counter() - start
        print(f"\n{reply}\n")
        print(f"   {totals['model_calls']} model calls, tools {totals['tool_calls']}")
        print(f"   {seconds:.1f} s, ${totals['cost']:.5f}")


def ep02(args):
    import trip_graph
    for trip_id in args.trips:
        print(f"\n== {trip_id}: {TRIPS[trip_id]['text']}")
        start = time.perf_counter()
        state, meter = trip_graph.run(TRIPS[trip_id]["text"])
        seconds = time.perf_counter() - start
        print(f"   trip:  {state['trip']}")
        for step in state["steps"]:
            print(f"   step:  {step}")
        print(f"   reply: {state['reply']}")
        print(f"   {meter.calls} model call(s), {meter.tokens_in} in / {meter.tokens_out} out tokens")
        print(f"   {seconds:.1f} s, ${meter.cost:.5f}")


def ep03(args):
    import react_agent
    for trip_id in args.trips:
        print(f"\n== {trip_id} (limits={args.limits}, output={args.output}): {TRIPS[trip_id]['text']}")
        start = time.perf_counter()
        run = react_agent.run(TRIPS[trip_id]["text"], args.limits, args.output)
        seconds = time.perf_counter() - start
        meter = run["meter"]
        print(f"   tools:   {run['tool_calls']}")
        print(f"   last:    {run['state']['messages'][-1].content[:200]}")
        print(f"   result:  {run['result']!r}")
        print(f"   repairs: {run['repairs']} (by hand), stopped by a limit: {run['stopped']}")
        for message in run["state"]["messages"]:
            if message.type == "tool" and message.name == "BookingResult" and "rror" in str(message.content):
                print(f"   ToolStrategy retry: {str(message.content)[:160]}")
        print(f"   {meter.calls} model calls, {meter.tokens_in} in / {meter.tokens_out} out tokens")
        print(f"   {seconds:.1f} s, ${meter.cost:.5f}")


DEMO_TURNS = [
    ("A", "Please remember for all my trips: I always want an aisle seat, and I never fly Garuda Wings."),
    ("A", "Find me Delhi to Mumbai flights on 10 Feb, evening."),
    ("A", "Book the cheapest one that fits what I told you."),
    ("B", "Which airline do I avoid, and what seat do I like?"),
    ("B", "Which flight did you book for me a minute ago?"),
]
LONG_TURNS = [
    "What is the cheapest saver fare from Delhi to Mumbai on 9 Feb?",
    "And on 10 Feb?",
    "And Mumbai to Bengaluru on 11 Feb?",
    "What about Bengaluru to Delhi on 12 Feb?",
    "Is the 9 Feb Delhi-Mumbai saver allowed for me under the policy?",
    "Remind me: which of those days was cheapest for Delhi to Mumbai, and what was the fare?",
]


def memory_turns(args, turns, traveller_id):
    import memory
    meter = llm_meter()
    run_id = time.strftime("%H%M%S")
    with memory.postgres_memory() as (checkpointer, store):
        agent = memory.build_agent(checkpointer, store, args.compaction)
        for thread, text in turns:
            thread_id = f"{args.command_name}-{thread}-{run_id}"
            start = time.perf_counter()
            calls_before = meter.calls
            cost_before = meter.cost
            reply, size = memory.say(agent, thread_id, traveller_id, text, meter)
            seconds = time.perf_counter() - start
            print(f"\n[{thread_id}] you: {text}")
            print(f"   desk: {reply}")
            print(f"   {size} messages in the thread, {meter.calls - calls_before} model calls,"
                  f" {seconds:.1f} s, ${meter.cost - cost_before:.5f}")
        print(f"\n   saved preferences for {traveller_id}: {memory.saved_preferences(store, traveller_id)}")
        last_thread = f"{args.command_name}-{turns[-1][0]}-{run_id}"
        history = list(agent.get_state_history({"configurable": {"thread_id": last_thread}}))
        print(f"   checkpoints saved for {last_thread}: {len(history)}")
    print(f"   total: {meter.calls} model calls, {meter.tokens_in} in / {meter.tokens_out} out, ${meter.cost:.5f}")


def llm_meter():
    import llm
    return llm.CostMeter()


def ep04(args):
    import memory
    if args.mode == "demo":
        args.command_name = "demo"
        memory_turns(args, DEMO_TURNS, "TR-02")
    elif args.mode == "long":
        args.command_name = f"long-{args.compaction}"
        memory_turns(args, [("A", text) for text in LONG_TURNS], "TR-02")
    else:
        meter = llm_meter()
        with memory.postgres_memory() as (checkpointer, store):
            agent = memory.build_agent(checkpointer, store, args.compaction)
            reply, size = memory.say(agent, args.thread, args.traveller, args.text, meter)
        print(f"{reply}\n   {size} messages in thread {args.thread}, ${meter.cost:.5f}")


def draw(args):
    import trip_graph
    picture = trip_graph.graph.get_graph()
    Path("docs/ep02-graph.mmd").write_text(picture.draw_mermaid())
    print("wrote docs/ep02-graph.mmd")
    if args.png:
        Path("docs/ep02-graph.png").write_bytes(picture.draw_mermaid_png())   # rendered by mermaid.ink
        print("wrote docs/ep02-graph.png")


def main():
    parser = argparse.ArgumentParser(description="YatraDesk demos")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("trips").set_defaults(func=show_trips, real=False)

    one = commands.add_parser("ep01", help="agent loop: plain Python, then LangGraph")
    one.add_argument("trips", nargs="+", choices=TRIPS)
    one.add_argument("--mode", choices=["plain", "graph"], default="plain")
    one.set_defaults(func=ep01, real=True)

    two = commands.add_parser("ep02", help="StateGraph: nodes, edges, conditional routing")
    two.add_argument("trips", nargs="+", choices=TRIPS)
    two.set_defaults(func=ep02, real=True)

    three = commands.add_parser("ep03", help="create_agent, stop conditions, validated output")
    three.add_argument("trips", nargs="+", choices=TRIPS)
    three.add_argument("--limits", choices=["none", "hand", "middleware"], default="middleware")
    three.add_argument("--output", choices=["hand", "tool"], default="tool",
                       help="hand: our JSON + repair loop. tool: response_format=ToolStrategy")
    three.set_defaults(func=ep03, real=True)

    four = commands.add_parser("ep04", help="memory: checkpointer, threads, store, compaction")
    four_modes = four.add_subparsers(dest="mode", required=True)
    four_demo = four_modes.add_parser("demo")
    four_long = four_modes.add_parser("long")
    four_chat = four_modes.add_parser("chat")
    four_chat.add_argument("thread")
    four_chat.add_argument("traveller")
    four_chat.add_argument("text")
    for sub in (four_demo, four_long, four_chat):
        sub.add_argument("--compaction", choices=["none", "hand", "middleware"], default="hand")
    four.set_defaults(func=ep04, real=True)

    picture = commands.add_parser("draw", help="draw the ep02 graph")
    picture.add_argument("--png", action="store_true", help="also render a PNG (uses the mermaid.ink web service)")
    picture.set_defaults(func=draw, real=False)

    args = parser.parse_args()
    if args.real:
        spent = budget.guard()   # stop before any model call if today's spend is too high
        print(f"OpenRouter spend today: ${spent:.4f}")
    args.func(args)


if __name__ == "__main__":
    main()

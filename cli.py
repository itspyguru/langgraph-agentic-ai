"""YatraDesk demos, one command per episode.

    python cli.py trips                     list the sample trip requests
    python cli.py ep01 T-01 --mode plain    the agent loop in plain Python
    python cli.py ep01 T-01 --mode graph    the same agent in LangGraph
"""
import argparse
import time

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


def main():
    parser = argparse.ArgumentParser(description="YatraDesk demos")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("trips").set_defaults(func=show_trips, real=False)

    one = commands.add_parser("ep01", help="agent loop: plain Python, then LangGraph")
    one.add_argument("trips", nargs="+", choices=TRIPS)
    one.add_argument("--mode", choices=["plain", "graph"], default="plain")
    one.set_defaults(func=ep01, real=True)

    args = parser.parse_args()
    if args.real:
        spent = budget.guard()   # stop before any model call if today's spend is too high
        print(f"OpenRouter spend today: ${spent:.4f}")
    args.func(args)


if __name__ == "__main__":
    main()

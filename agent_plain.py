"""ep01, part 1: an agent with no framework. It is just an LLM, a loop and our tools."""
import json

import llm
from tools import TOOLS, now

SYSTEM = f"""You are YatraDesk, a company travel desk. Today is {now():%A %d %B %Y, %H:%M} IST.
Book a trip in this order: look up the traveller, search flights, check the fare against the policy,
hold a seat, pay for the hold, then email the traveller a confirmation.
Only book a fare the policy allows. Never invent flights. If you cannot book, say why in one short paragraph."""


def schema(name, description, properties):
    """One tool, described in the JSON format the model reads."""
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {key: {"type": "string"} for key in properties},
                "required": properties,
            },
        },
    }


TOOL_SCHEMAS = [
    schema("search_flights", "Find flights on one date. Airport codes like DEL, BOM. date is YYYY-MM-DD.",
           ["origin", "dest", "date"]),
    schema("get_traveller", "Look up a traveller by id, like TR-01.", ["traveller_id"]),
    schema("check_policy", "Check a fare class (saver, flexi, business) on a flight against the travel policy.",
           ["traveller_id", "flight_id", "fare_class"]),
    schema("hold_seat", "Hold one seat for 15 minutes.", ["flight_id", "fare_class", "traveller_id"]),
    schema("pay_for_hold", "Pay for a held seat.", ["hold_id"]),
    schema("send_email", "Email the traveller.", ["to", "subject", "body"]),
]
MAX_TURNS = 12   # a safety net: never loop forever


def run(request):
    """Run one trip request to the end. Returns the final reply and the run's stats."""
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": request},
    ]
    totals = {"model_calls": 0, "tool_calls": [], "seconds": 0.0, "cost": 0.0}

    for turn in range(MAX_TURNS):
        message, stats = llm.chat(messages, tools=TOOL_SCHEMAS)
        totals["model_calls"] += 1
        totals["seconds"] += stats["seconds"]
        totals["cost"] += stats["cost"]
        messages.append(message.model_dump(exclude_none=True))

        if not message.tool_calls:      # no tool asked for: the model is done
            return message.content, totals

        for call in message.tool_calls:
            name = call.function.name
            args = json.loads(call.function.arguments)
            print(f"   tool: {name}({args})")
            result = TOOLS[name](**args)
            totals["tool_calls"].append(name)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})

    return "Stopped: too many turns.", totals

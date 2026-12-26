"""ep26: the regression gate. Before a prompt (or the agent) ships, it must pass five checks on the eval sets.
One failed check is enough to stop it: "2/5 failed, don't ship" and exit code 1, so CI blocks the merge.

The thresholds are written down here, in git, next to the code: a change to a threshold is a change anyone can
see in review, not a number someone lowered on a dashboard."""
import llm_evals
import agent_evals

CHECKS = [
    # name, where the number comes from, the minimum
    ("desk: judge pass rate", "desk_pass", 0.85),
    ("desk: faithfulness", "desk_faithfulness", 0.85),
    ("desk: says so when the sources don't answer", "desk_abstain", 0.75),
    ("agent: right outcome (status, flight, payments)", "agent_outcome", 0.80),
    ("agent: tool-call accuracy", "agent_tool_accuracy", 0.95),
]


def measure(desk_rows, agent_rows):
    desk = llm_evals.scores(desk_rows)
    agent = agent_evals.summary(agent_rows)
    return {
        "desk_pass": desk["judge_pass"] or 0.0,
        "desk_faithfulness": desk["faithfulness"] or 0.0,
        "desk_abstain": desk["abstained_right"] / desk["unanswerable"] if desk["unanswerable"] else 1.0,
        "agent_outcome": agent["outcome"],
        "agent_tool_accuracy": agent["tool_accuracy"],
    }


def decide(numbers):
    """Each check: (name, value, minimum, passed). Then the verdict line."""
    results = [(name, numbers[key], minimum, numbers[key] >= minimum) for name, key, minimum in CHECKS]
    failed = sum(1 for result in results if not result[3])
    if failed:
        verdict = f"{failed}/{len(results)} failed, don't ship"
    else:
        verdict = f"all {len(results)} passed, ship it"
    return results, failed == 0, verdict


def run(version, desk_chat=None, build_agent=None, agent_cases=None):
    desk_rows = llm_evals.evaluate(version, chat=desk_chat, relevance=False)
    agent_rows = agent_evals.run_all(agent_cases if agent_cases is not None else agent_evals.load_cases("hand"),
                                     build_agent)
    numbers = measure(desk_rows, agent_rows)
    results, ok, verdict = decide(numbers)
    return {"version": version, "numbers": numbers, "results": results, "ok": ok, "verdict": verdict,
            "desk": desk_rows, "agent": agent_rows}

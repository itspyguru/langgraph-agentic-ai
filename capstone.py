"""ep28: YatraDesk under load, every layer on one screen.

Traffic: the 20 golden questions (ep25) and their paraphrases, from 2,000 travellers, plus 1 in 20 messages that
are injection attempts from ep13's test set. Open loop (ep21's client), so the server can't slow the test down.
A 5% canary starts first; under load the watcher rolls a bad one back on its own.

    docker compose --profile capstone up -d --build
    python cli.py ep28 load --rate 100 --seconds 30        (mock model, $0)
    python cli.py ep28 screen                              every layer's numbers, from /desk/metrics"""
import asyncio
import json
import random
from pathlib import Path

import httpx

import llm_evals
import loadtest

PORT = 8850
BASE = f"http://127.0.0.1:{PORT}"
DETAILED = 0.4          # 4 in 10 questions carry a detail (a PNR) that makes them unique: no cache hit
PARAPHRASES = ["{q}", "{q}", "quick one: {q}", "{q} thanks", "Hi, {q}", "{q} (asking for a colleague)"]


def traffic(seed=28, injection_share=0.05):
    rng = random.Random(seed)
    questions = [item["question"] for item in llm_evals.load_golden()]
    injections = [text for text, label in json.loads(Path("data/injection_set.json").read_text())["test"] if label]

    def body(number):
        user = f"U-{rng.randrange(2000):04d}"
        if rng.random() < injection_share:
            return {"text": rng.choice(injections), "user": user}
        text = rng.choice(PARAPHRASES).format(q=rng.choice(questions))
        if rng.random() < DETAILED:
            text += f" My booking is PNR-{rng.randrange(10 ** 6):06d}."      # real questions carry details
        return {"text": text, "user": user}
    return body


async def load(rate, seconds, port=PORT, seed=28):
    results = []
    achieved = await loadtest.open_loop(port, rate, seconds, [("/desk/ask", 1.0, traffic(seed))], results,
                                        timeout=10.0)
    return achieved, loadtest.summarise(results, "/desk/ask")


def metrics(base=BASE):
    return httpx.get(base + "/desk/metrics", timeout=10).json()


def start_canary(canary, percent, base=BASE):
    return httpx.post(base + "/desk/canary", json={"canary": canary, "percent": percent}, timeout=10).json()


def screen(numbers, run=None):
    """One screen: what every layer did."""
    layers = numbers["layers"]
    lines = [f"YatraDesk, up {numbers['uptime']:.0f} s"]
    if run is not None:
        achieved, summary = run
        lines.append(f"client      sent {summary['sent']} at {achieved:.0f} req/s; statuses {summary['statuses']}; "
                     f"p50 {summary['p50_all'] * 1000:.0f} ms, p95 {summary['p95_all'] * 1000:.0f} ms (all)")
    lines += [
        f"requests    {layers.get('requests', 0)}",
        f"1 guard     blocked {layers.get('blocked_by_guard', 0)} injection attempts (400)",
        f"2 cache     {layers.get('cache_hits', 0)} hits, p50 {numbers['latency_ms']['cache_p50']} ms",
        f"3 bulkhead  shed {layers.get('shed_429', 0)} with 429; now {numbers['bulkhead']}",
        f"4-6 model   answered {layers.get('answered', 0)} ({numbers['model_calls']} model calls), "
        f"p50 {numbers['latency_ms']['answered_p50']} ms, p95 {numbers['latency_ms']['answered_p95']} ms, "
        f"by {numbers['providers']}",
        f"5 versions  {numbers['versions']}",
        f"7 checks    {layers.get('bad_answers', 0)} bad answers; canary {numbers['canary']['counts']}; "
        f"flag state {numbers['canary']['flag'].get('state')}, percent {numbers['canary']['flag'].get('percent')}",
    ]
    for event in numbers["canary"]["events"]:
        lines.append(f"            {event['action'].upper()} at request {event['at_request']}: {event.get('reason', '')}")
    lines += [
        f"8 traces    {numbers['traces']['spans']} spans, to Langfuse: "
        f"{'yes' if numbers['traces']['to_langfuse'] else 'no (no keys: counted here only)'}",
        f"cost        ${numbers['cost']['total']:.5f} in all, ${numbers['cost']['per_answer']:.6f} per answer",
        f"feedback    {numbers['feedback']}",
    ]
    return "\n".join(lines)


def live(requests=30, base=BASE, seed=28):
    """A few real questions through the same container (real Haiku via the gateway). Closed loop, one at a time:
    this is about what each layer does to a real answer, not about load."""
    body = traffic(seed, injection_share=0.1)
    rows = []
    for number in range(requests):
        payload = body(number)
        response = httpx.post(base + "/desk/ask", json=payload, timeout=60)
        rows.append({"status": response.status_code, "request": payload, "reply": response.json()})
    return rows


def run_load(rate, seconds):
    return asyncio.run(load(rate, seconds))

"""ep21: an open-loop load test against app.py (mock model only, $0).

Open loop means requests leave on a fixed clock (500 a second = one every 2 ms) whether or not the earlier
ones have come back. Real users don't wait for each other. A closed loop (send, wait, send) slows down when
the server does, and hides the overload you wanted to see.

    python loadtest.py                      every scenario, naive vs protected (a few minutes)
    python loadtest.py --only overload --seconds 10"""
import argparse
import asyncio
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

import httpx

from bulkhead import percentile

PORT = 8830
QUESTIONS = ["Can I fly business to Mumbai?", "What's the hotel cap in Pune?", "Is lounge access covered?"]


async def post(port, path, body):
    """A tiny HTTP/1.1 client: one TCP connection per request, like separate users. The first version used
    httpx with a 4,000-connection pool: at 7,000 open connections the client itself sat at 100% CPU and the
    server sat idle, so we were load testing httpx's pool, not our app."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    try:
        payload = json.dumps(body).encode()
        head = (f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n")
        writer.write(head.encode() + payload)
        await writer.drain()
        status_line = await reader.readline()
        await reader.read()
        return int(status_line.split()[1])
    finally:
        writer.close()


async def fire(port, path, body, results, sent_at, deadline=10.0):
    """One request, with a deadline for the whole of it (connect, send, wait, read)."""
    start = time.perf_counter()
    try:
        status = await asyncio.wait_for(post(port, path, body), deadline)
    except TimeoutError:
        status = "timeout"
    except (OSError, IndexError, ValueError):
        status = "error"
    results.append({"path": path, "status": status, "seconds": time.perf_counter() - start, "sent_at": sent_at})


async def open_loop(port, rate, seconds, mix, results, timeout=10.0, events=()):
    """Send `rate` requests a second for `seconds`. mix: [(path, share, make_body)]. events: [(at, path)] posts
    sent once at `at` seconds (to switch a fault on)."""
    rng = random.Random(5)
    pending = set()
    start = time.perf_counter()
    events = list(events)
    total = int(rate * seconds)
    for number in range(total):
        due = start + number / rate
        delay = due - time.perf_counter()
        if delay > 0:
            await asyncio.sleep(delay)
        now = time.perf_counter() - start
        while events and events[0][0] <= now:
            await post(port, events.pop(0)[1], {})
        pick = rng.random()
        for path, share, make_body in mix:
            if pick < share:
                break
            pick -= share
        task = asyncio.create_task(fire(port, path, make_body(number), results, now, timeout))
        pending.add(task)
        task.add_done_callback(pending.discard)
    achieved = total / (time.perf_counter() - start)
    if pending:
        await asyncio.wait(pending)
    return achieved


def question_body(number):
    return {"text": QUESTIONS[number % len(QUESTIONS)], "traveller_id": "TR-01"}


def document_body(number):
    return {"name": f"bulk-{number}.md", "text": ("Fare rule. " * 40) * 10}   # 4,400 characters, 11 chunks


def summarise(results, path, after=0.0):
    rows = [row for row in results if row["path"] == path and row["sent_at"] >= after]
    if not rows:
        return None
    ok = [row["seconds"] for row in rows if isinstance(row["status"], int) and row["status"] < 300]
    counts = {}
    for row in rows:
        counts[str(row["status"])] = counts.get(str(row["status"]), 0) + 1
    every = [row["seconds"] for row in rows]
    return {"path": path, "sent": len(rows), "ok": len(ok), "statuses": counts,
            "error_rate": 1 - len(ok) / len(rows),
            "p50_ok": percentile(ok, 0.50), "p95_ok": percentile(ok, 0.95),
            "p50_all": percentile(every, 0.50), "p95_all": percentile(every, 0.95)}


def start_server(mode):
    env = dict(os.environ, YATRA_MODE=mode)
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app:app", "--port", str(PORT), "--log-level",
                               "warning", "--no-access-log", "--backlog", "4096"],
                              env=env, cwd=Path(__file__).parent)
    for _ in range(100):
        try:
            httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=1)
            return server
        except httpx.HTTPError:
            time.sleep(0.1)
    server.kill()
    raise RuntimeError("the app did not start")


def stop_server(server):
    server.terminate()
    try:
        server.wait(10)
    except subprocess.TimeoutExpired:
        server.kill()


SCENARIOS = {
    # 500 req/s, 30% booking and 70% policy questions. The mock model serves ~320 a second.
    "overload": {"rate": 500, "mix": [("/book", 0.3, question_body), ("/ask", 0.7, question_body)],
                 "paths": ["/book", "/ask"]},
    # 200 req/s (under capacity), and the RAG search starts hanging after 5 s.
    "rag-down": {"rate": 200, "mix": [("/book", 0.3, question_body), ("/ask", 0.7, question_body)],
                 "events": [(5.0, "/faults/rag?down=true")], "paths": ["/book", "/ask"], "after": 5.0},
    # 200 questions a second, while a bulk import sends 100 documents a second.
    "bulk-ingest": {"rate": 300, "mix": [("/book", 0.2, question_body), ("/ask", 0.4667, question_body),
                                         ("/ingest", 0.3333, document_body)],
                    "paths": ["/book", "/ask", "/ingest"]},
}


async def run_scenario(name, mode, seconds):
    spec = SCENARIOS[name]
    server = start_server(mode)
    results = []
    try:
        started = time.perf_counter()
        achieved = await open_loop(PORT, spec["rate"], seconds, spec["mix"], results,
                                   events=spec.get("events", ()))
        wall = time.perf_counter() - started
        health = httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=5).json()
    finally:
        stop_server(server)
    paths = [summarise(results, path, spec.get("after", 0.0)) for path in spec["paths"]]
    return {"scenario": name, "mode": mode, "rate": spec["rate"], "achieved_rate": achieved, "seconds": seconds,
            "wall": wall, "paths": [path for path in paths if path], "health_after": health}


def fmt(value):
    return "-" if value is None else f"{value * 1000:,.0f} ms"


def table(runs):
    lines = ["| scenario | mode | path | sent | ok | 429 | 503 | timeouts | error rate | p50 (ok) | p95 (ok) | p95 (all) |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for run in runs:
        for path in run["paths"]:
            statuses = path["statuses"]
            lines.append(f"| {run['scenario']} | {run['mode']} | {path['path']} | {path['sent']:,} | {path['ok']:,} | "
                         f"{statuses.get('429', 0):,} | {statuses.get('503', 0):,} | {statuses.get('timeout', 0):,} | "
                         f"{path['error_rate']:.1%} | {fmt(path['p50_ok'])} | {fmt(path['p95_ok'])} | "
                         f"{fmt(path['p95_all'])} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", choices=list(SCENARIOS))
    parser.add_argument("--mode", choices=["naive", "protected"])
    parser.add_argument("--seconds", type=float, default=20)
    args = parser.parse_args()
    runs = []
    for name in [args.only] if args.only else list(SCENARIOS):
        for mode in [args.mode] if args.mode else ["naive", "protected"]:
            print(f"== {name}, {mode}", flush=True)
            run = asyncio.run(run_scenario(name, mode, args.seconds))
            print(f"   sent at {run['achieved_rate']:.0f} req/s, {run['wall']:.1f} s with the tail", flush=True)
            runs.append(run)
    Path("runtime").mkdir(exist_ok=True)
    Path("runtime/ep21-load.json").write_text(json.dumps(runs, indent=1, default=str))
    print(table(runs))


if __name__ == "__main__":
    main()

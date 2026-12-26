"""ep20 benchmark, run inside a free Kaggle T4 notebook (the client runs next to the server: a Kaggle kernel
can't take requests from outside without a tunnel, and we don't open one).

We serve Qwen2.5-1.5B-Instruct (Apache 2.0) with vLLM's OpenAI-compatible server in fp16 (the T4 has no bf16)
and measure:
    1. KV-cache use per concurrent user, TTFT and tokens/s at 1, 4, 16 and 64 users
    2. prefix caching on vs off, with a shared ~1,500-token policy prefix
    3. speculative decoding: n-gram (prompt lookup) and a draft model (Qwen2.5-0.5B), single user
    4. ep18's gateway with our server as model A, then the server killed: the breaker opens, model B answers
Results go to /kaggle/working/results.json. scripts/make_kaggle_bench.py builds bench.py from this file,
gateway.py and three policy documents."""
import asyncio
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

WORK = "/kaggle/working"
MODEL = "Qwen/Qwen2.5-1.5B-Instruct"     # Apache 2.0
DRAFT = "Qwen/Qwen2.5-0.5B-Instruct"     # Apache 2.0, same tokenizer
PORT = 8000
RESULTS = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "runs": []}
VLLM_SPEC = os.environ.get("VLLM_SPEC", "vllm")
BACKEND = None                           # set if the spike found the default attention backend fails on a T4

QUESTIONS = [
    "What is the fare cap for a manager?",
    "Can a staff member fly business class on a 5-hour flight?",
    "How many days ahead must I book?",
    "Who approves a booking made 3 days before the flight?",
    "Can I expense lounge access?",
    "What is the hotel cap in Mumbai?",
    "Is a non-refundable fare over 6,000 rupees allowed?",
    "What does form TA-7 do?",
]


def save():
    with open(f"{WORK}/results.json", "w") as handle:
        json.dump(RESULTS, handle, indent=1)


def sh(command, timeout=1800):
    done = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout)
    return done.returncode, done.stdout + done.stderr


def http_get(path, timeout=5):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=timeout) as response:
        return response.read().decode()


def start_server(label, extra=()):
    log_path = f"{WORK}/server-{label}.log"
    command = [sys.executable, "-m", "vllm.entrypoints.openai.api_server", "--model", MODEL, "--dtype", "half",
               "--max-model-len", "4096", "--gpu-memory-utilization", "0.85", "--port", str(PORT),
               "--served-model-name", "qwen-1.5b", *extra]
    env = dict(os.environ, CUDA_VISIBLE_DEVICES="0")
    if BACKEND:
        env["VLLM_ATTENTION_BACKEND"] = BACKEND
    log = open(log_path, "w")
    server = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, env=env)
    start = time.time()
    while time.time() - start < 900:
        if server.poll() is not None:
            break
        try:
            http_get("/health", 2)
            info = {"label": label, "args": list(extra), "startup_s": round(time.time() - start, 1)}
            info.update(read_log(log_path))
            return server, info
        except OSError:
            time.sleep(2)
    server.kill()
    with open(log_path) as handle:
        tail = handle.read()[-4000:]
    return None, {"label": label + " (failed)", "args": list(extra), "backend": BACKEND, "error": tail}


def read_log(path):
    with open(path) as handle:
        text = handle.read()
    found = {}
    match = re.search(r"GPU KV cache size: ([\d,]+) tokens", text)
    if match:
        found["kv_cache_tokens"] = int(match.group(1).replace(",", ""))
    match = re.search(r"Maximum concurrency for ([\d,]+) tokens per request: ([\d.]+)x", text)
    if match:
        found["max_concurrency"] = {"tokens_per_request": match.group(1), "x": float(match.group(2))}
    match = re.search(r"Available KV cache memory: ([\d.]+) GiB", text)
    if match:
        found["kv_cache_gib"] = float(match.group(1))
    backends = sorted(set(re.findall(r"Using (\w+) (?:attention )?backend", text)))
    found["backends"] = backends
    match = re.search(r"Model loading took ([\d.]+) GiB", text)
    if match:
        found["weights_gib"] = float(match.group(1))
    return found


def stop_server(server):
    if server is None:
        return
    server.terminate()
    try:
        server.wait(60)
    except subprocess.TimeoutExpired:
        server.kill()
    time.sleep(5)


def metric(text, name):
    total = 0.0
    seen = False
    for line in text.splitlines():
        if line.startswith(name + "{") or line.startswith(name + " "):
            total += float(line.rsplit(" ", 1)[1])
            seen = True
    return total if seen else None


def metrics():
    text = http_get("/metrics")
    names = {"kv": ["vllm:kv_cache_usage_perc", "vllm:gpu_cache_usage_perc"],
             "prefix_hits": ["vllm:prefix_cache_hits_total", "vllm:gpu_prefix_cache_hits_total"],
             "prefix_queries": ["vllm:prefix_cache_queries_total", "vllm:gpu_prefix_cache_queries_total"],
             "spec_accepted": ["vllm:spec_decode_num_accepted_tokens_total"],
             "spec_drafts": ["vllm:spec_decode_num_draft_tokens_total"]}
    found = {}
    for key, options in names.items():
        for name in options:
            value = metric(text, name)
            if value is not None:
                found[key] = value
                break
    return found


async def one_request(client, messages, max_tokens):
    start = time.perf_counter()
    first = None
    tokens = 0
    stream = await client.chat.completions.create(model="qwen-1.5b", messages=messages, max_tokens=max_tokens,
                                                  temperature=0, stream=True,
                                                  stream_options={"include_usage": True})
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content and first is None:
            first = time.perf_counter() - start
        if chunk.usage:
            tokens = chunk.usage.completion_tokens
    total = time.perf_counter() - start
    return {"ttft": first, "seconds": total, "tokens": tokens}


async def load(users, requests, prefix, max_tokens=128, unique_prefix=False):
    """`users` requests in flight at once, `requests` in all. Every request shares the same long system
    prompt (the policy) unless unique_prefix, then each gets its own (a cache can't help)."""
    from openai import AsyncOpenAI
    async with AsyncOpenAI(base_url=f"http://127.0.0.1:{PORT}/v1", api_key="none", max_retries=0,
                           timeout=300) as client:
        return await run_load(client, users, requests, prefix, max_tokens, unique_prefix)


async def run_load(client, users, requests, prefix, max_tokens, unique_prefix):
    before = metrics()
    peak = {"kv": 0.0}
    done = []
    queue = list(range(requests))

    async def user():
        while queue:
            number = queue.pop()
            system = prefix if not unique_prefix else f"Request {number} of {time.time()}.\n" + prefix
            messages = [{"role": "system", "content": system},
                        {"role": "user", "content": QUESTIONS[number % len(QUESTIONS)]}]
            done.append(await one_request(client, messages, max_tokens))

    async def watch():
        while True:
            try:
                peak["kv"] = max(peak["kv"], metrics().get("kv", 0.0))
            except OSError:
                pass
            await asyncio.sleep(0.1)

    watcher = asyncio.create_task(watch())
    start = time.perf_counter()
    await asyncio.gather(*(user() for _ in range(users)))
    wall = time.perf_counter() - start
    watcher.cancel()
    after = metrics()
    ttfts = sorted(row["ttft"] for row in done if row["ttft"] is not None)
    out_tokens = sum(row["tokens"] for row in done)
    per_user = [row["tokens"] / row["seconds"] for row in done if row["seconds"] > 0]
    result = {"users": users, "requests": requests, "wall_s": round(wall, 2),
              "ttft_p50": ttfts[len(ttfts) // 2], "ttft_p95": ttfts[min(len(ttfts) - 1, int(0.95 * len(ttfts)))],
              "tokens_per_s_total": round(out_tokens / wall, 1),
              "tokens_per_s_per_user": round(sum(per_user) / len(per_user), 1),
              "kv_peak_perc": round(peak["kv"] * 100, 2)}
    for key in ["prefix_hits", "prefix_queries", "spec_accepted", "spec_drafts"]:
        if key in after:
            result[key] = after[key] - before.get(key, 0.0)
    return result


COPY_TASK = ("Rewrite the 'P-01 Fare cap per grade' section of the policy above word for word, changing only the "
             "staff cap from ₹7,000 to ₹7,500.")
FREE_TASK = "Write a short, friendly email to a traveller saying their Delhi to Mumbai flight is booked."


async def single(prefix, task, max_tokens=200, repeat=3):
    from openai import AsyncOpenAI
    before = metrics()
    rows = []
    async with AsyncOpenAI(base_url=f"http://127.0.0.1:{PORT}/v1", api_key="none", max_retries=0,
                           timeout=300) as client:
        for _ in range(repeat):
            messages = [{"role": "system", "content": prefix}, {"role": "user", "content": task}]
            rows.append(await one_request(client, messages, max_tokens))
    after = metrics()
    best = rows[1:] or rows
    result = {"tokens": best[0]["tokens"],
              "tokens_per_s": round(sum(row["tokens"] / row["seconds"] for row in best) / len(best), 1),
              "ttft": round(sum(row["ttft"] for row in best) / len(best), 3)}
    if "spec_accepted" in after and "spec_drafts" in after:
        drafts = after["spec_drafts"] - before.get("spec_drafts", 0.0)
        accepted = after["spec_accepted"] - before.get("spec_accepted", 0.0)
        result["acceptance"] = round(accepted / drafts, 3) if drafts else None
    return result


async def gateway_demo(server):
    """ep18's gateway, model A = our own server. Five calls, then we kill the server and send five more."""
    import gateway
    own = gateway.OpenAIProvider("qwen-on-t4", "qwen-1.5b", f"http://127.0.0.1:{PORT}/v1", "none")
    stand_in = gateway.FakeProvider("model-B (stand-in for Haiku)", latency=0.3)
    chain = gateway.Gateway([gateway.Route(own, timeout=10, attempts=2, breaker=gateway.CircuitBreaker(3, 60)),
                             gateway.Route(stand_in, timeout=10)])
    rows = []
    for number in range(10):
        if number == 5:
            server.kill()
            server.wait()
        answer = await chain.complete([{"role": "user", "content": QUESTIONS[number % len(QUESTIONS)]}])
        rows.append({"call": number + 1, "served_by": answer.source, "attempts": answer.attempts,
                     "seconds": round(answer.seconds, 3), "events": answer.events, "text": answer.text[:120]})
    return rows


def main():
    global BACKEND
    code, out = sh("nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader")
    RESULTS["gpu"] = out.strip()
    code, out = sh(f"{sys.executable} -m pip install -q '{VLLM_SPEC}'")
    RESULTS["install"] = {"spec": VLLM_SPEC, "rc": code, "tail": out[-1500:]}
    code, out = sh(f"{sys.executable} -c 'import vllm, torch; print(vllm.__version__, torch.__version__)'")
    RESULTS["versions"] = out.strip()[-300:]
    BACKEND = os.environ.get("VLLM_BACKEND") or None
    save()
    with open(f"{WORK}/prefix.txt") as handle:      # written by bench.py's header
        prefix = handle.read()

    server, info = start_server("prefix-on")
    RESULTS["runs"].append(info)
    save()
    fallbacks = [("backend", "TRITON_ATTN"), ("backend", "FLEX_ATTENTION"), ("version", "vllm==0.30.0"),
                 ("version", "vllm==0.20.0"), ("version", "vllm==0.10.2")]
    while server is None and fallbacks:
        # the spike's plan, in case the newest vLLM won't serve on a T4: other attention backends, then older vLLMs
        kind, value = fallbacks.pop(0)
        if kind == "backend":
            BACKEND = value
        else:
            BACKEND = None
            code, out = sh(f"{sys.executable} -m pip install -q '{value}'")
            RESULTS.setdefault("fallback_installs", []).append({"spec": value, "rc": code, "tail": out[-800:]})
            code, out = sh(f"{sys.executable} -c 'import vllm, torch; print(vllm.__version__, torch.__version__)'")
            RESULTS["versions"] = out.strip()[-300:]
        server, info = start_server(f"prefix-on ({value})")
        RESULTS["runs"].append(info)
        save()
    if server is None:
        RESULTS["verdict"] = "the server did not start with any vLLM we tried"
        save()
        return
    info["label"] = "prefix-on"
    RESULTS["verdict"] = f"served with {RESULTS['versions']}, backend {BACKEND or 'default'}"
    asyncio.run(load(2, 4, prefix))                        # warm-up, not recorded
    info["load"] = [asyncio.run(load(users, max(8, users * 2), prefix)) for users in [1, 4, 16, 64]]
    info["load_unique_prefix"] = [asyncio.run(load(users, max(8, users * 2), prefix, unique_prefix=True))
                                  for users in [1, 16]]
    info["single_copy"] = asyncio.run(single(prefix, COPY_TASK))
    info["single_free"] = asyncio.run(single(prefix, FREE_TASK))
    save()
    info["gateway"] = asyncio.run(gateway_demo(server))
    stop_server(server)
    save()

    server, info = start_server("prefix-off", ["--no-enable-prefix-caching"])
    RESULTS["runs"].append(info)
    if server is not None:
        asyncio.run(load(2, 4, prefix))
        info["load"] = [asyncio.run(load(users, max(8, users * 2), prefix)) for users in [1, 16]]
        stop_server(server)
    save()

    specs = [("ngram", {"method": "ngram", "num_speculative_tokens": 4, "prompt_lookup_max": 4,
                        "prompt_lookup_min": 2}),
             ("draft", {"method": "draft_model", "model": DRAFT, "num_speculative_tokens": 4}),
             ("draft-legacy", {"model": DRAFT, "num_speculative_tokens": 4})]
    for label, spec in specs:
        if label == "draft-legacy" and any(run.get("label") == "spec-draft" and "error" not in run
                                           for run in RESULTS["runs"]):
            continue
        server, info = start_server(f"spec-{label}", ["--speculative-config", json.dumps(spec)])
        RESULTS["runs"].append(info)
        if server is not None:
            asyncio.run(load(1, 2, prefix))
            info["single_copy"] = asyncio.run(single(prefix, COPY_TASK))
            info["single_free"] = asyncio.run(single(prefix, FREE_TASK))
            info["load"] = [asyncio.run(load(16, 32, prefix))]
            stop_server(server)
        save()
    RESULTS["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    save()


if __name__ == "__main__":
    main()

# Milestone 4 results: Production, ep18–ep23 (26 Dec 2026)

Real runs on this VPS (4 CPUs, 15 GB, shared with other jobs). Model calls go to OpenRouter: model A is
`anthropic/claude-haiku-5.5` ($0.10 / $0.50 per M tokens), model B is `google/gemini-2.5-flash-lite`
($0.10 / $0.40). **Every load test uses the mock model** (`bulkhead.MockLLM`), never a real one: 500 req/s for
20 s is 10,000 requests, about $6 on Haiku, twice the daily cap. ep20 runs on a free Kaggle T4.

New pins: `fastapi==0.168.5` (ep21). ep22 adds `requirements-app.txt`, the subset the image installs (no torch).
Kaggle installs its own vLLM inside the kernel; nothing GPU-related is in `requirements.txt`.

**Each tag runs on its own.** Each tag was checked out into a clean worktree with a new Python 3.12 venv,
installed from that tag's `requirements.txt` with pip only, and tested with no API key:

| Tag | Tests (no key, Postgres up) | `ruff` (STANDARD rules) | lines matching `;\s*\S` | venv size |
|---|---|---|---|---|
| ep18 | 125 passed | clean | 1 (inside a string: `"; ".join`) | 2.1 GB |
| ep19 | 132 passed | clean | 1 | 2.1 GB |
| ep20 | 137 passed | clean | 6 (shell commands in the Kaggle kernels' strings, prose) | 2.1 GB |
| ep21 | 144 passed | clean | 6 | 2.1 GB |
| ep22 | 148 passed | clean | 7 (+ `line.split(";")` in a test) | 2.1 GB |
| ep23 | 155 passed | clean | 7 | 2.1 GB |

No `;` statement anywhere: every hit is inside a string or a comment. The Postgres tests (ep22's booking across a
new process, ep23's real process crash) ran, they didn't skip. With Postgres down they skip.

## ep18: the model gateway

`python cli.py ep18 faults [--verbose] | jitter | graph | middleware [--live] | live`.

**Fault injection** (`ep18 faults`, fake providers, 0.3 s timeouts, 3 tries on A and 2 on B, $0, 4.9 s for all):

| scenario | what tripped | served by | attempts | time |
|---|---|---|---|---|
| healthy | nothing | model-A | 1 | 0.05 s |
| model A hangs | timeout x3, then fallback to B | model-B | 4 | 1.02 s |
| model A fails twice, then works | retry with backoff | model-A | 3 | 0.22 s |
| model A says 429, Retry-After 0.5 s | retry waits for Retry-After | model-A | 2 | 0.6 s |
| model A says 400 bad request | no retry: straight to B | model-B | 2 | 0.1 s |
| model A down, call 1 | retries, then B | model-B | 4 | 0.27 s |
| model A down, call 2 | retries, then B | model-B | 4 | 0.28 s |
| model A down, call 3 | retries, then B | model-B | 4 | 0.33 s |
| model A down, call 4 | breaker open: A skipped | model-B | 1 | 0.05 s |
| model A down, call 5 | breaker open: A skipped | model-B | 1 | 0.05 s |
| 1 s later, A is back | half-open probe works, breaker closes | model-A | 1 | 0.05 s |
| 12 calls at once, A limited to 5/s | token bucket: overflow to B | model-A x5, model-B x7 | 12 | 0.05 s |
| A and B both down, answer cached | cached answer | cache | 5 | 0.38 s |
| A and B both down, nothing cached | polite refusal | refusal | 5 | 0.38 s |

Model A was called 9 times for the first three "down" calls and not once for calls 4 and 5: that is the breaker's
whole point, on one screen.

**Live** (`ep18 live`, real Haiku and Gemini, faults injected around the real Haiku, 7 model calls, $0.0001):

| case | served by | attempts | time | cost |
|---|---|---|---|---|
| normal | haiku-5.5 | 1 | 1.02 s | $0.000049 |
| Haiku down (injected 500s) | gemini-flash-lite | 4 | 1.17 s | $0.000032 |
| Haiku timeout 0.01 s (a real timeout) | gemini-flash-lite | 4 | 1.11 s | $0.000032 |
| both down (injected), cached | cache | 6 | 0.58 s | $0 |

Both models gave the same answer from P-02 ("No: business class is for directors or flights over 4 hours").

**LangGraph's own way** (`ep18 graph`): `add_node(..., timeout=TimeoutPolicy(run_timeout=0.3),
retry_policy=RetryPolicy(max_attempts=3, initial_interval=0.1), error_handler=try_model_b)`, where the handler
takes a `NodeError` and returns `Command(goto="model_b")`:

| case | served by | A calls | B calls | time |
|---|---|---|---|---|
| healthy | model-A | 1 | 0 | 0.05 s |
| A hangs | model-B | 3 | 1 | 2.81 s |
| A fails once | model-A | 2 | 0 | 0.93 s |
| A and B fail | refusal | 3 | 3 | 2.83 s |

The handler saw `NodeTimeoutError: Node 'model_a' exceeded its run timeout of 0.300s`.

**The middleware** (`ep18 middleware --live`): `ModelRetryMiddleware(max_retries=2)` + `ModelFallbackMiddleware(B)`,
with A always failing and B failing once:

| middleware order | A calls | B calls |
|---|---|---|
| `[fallback, retry]` (fallback outside) | 3 | 2 |
| `[retry, fallback]` (retry outside) | 2 | 2 |

The first in the list is the outermost. Fallback outside means "retry A, then retry B". Live, Haiku with a 0.01 s
timeout fell back to Gemini in 1.1 s (23 in / 49 out tokens).

## ep19: caching at every level

`python cli.py ep19 exact | semantic | prefix | kv [--context 32768]`.

**Exact cache**: hit, hit (case and spaces normalised), and a miss on "Can I expense the lounge?", which means the
same thing.

**Semantic cache** (`ep19 semantic`, `gte-small` on the CPU, 24 questions in 9.0 s, $0). The pairs, by similarity:

| similarity | is the cached answer right? | in the cache | new question |
|---|---|---|---|
| 0.995 | **different answer** | Can I fly business class on a flight over 4 hours? | Can I fly business class on a flight under 4 hours? |
| 0.973 | **different answer** | Is a non-refundable fare over 6,000 allowed? | Is a non-refundable fare over 4,000 allowed? |
| 0.960 | same answer | Do I need approval to book 3 days before departure? | Is a booking 3 days ahead allowed without approval? |
| 0.956 | **different answer** | Book TR-01 DEL to BOM on 10 Feb | Book TR-01 DEL to BLR on 10 Feb |
| 0.954 | **different answer** | Can a director fly business class? | Can a manager fly business class? |
| 0.940 | **different answer** | What is the fare cap for staff? | What is the fare cap for managers? |
| 0.940 | same answer | Can a staff-grade employee fly business class? | Is business class allowed for staff grade? |
| 0.927 | **different answer** | Can I take a saver fare to Goa? | Can I take a flexi fare to Goa? |
| 0.919 | same answer | What is the meal and seat allowance per flight? | How much can I claim for meals and seat selection? |
| 0.918 | same answer | What is the fare cap for managers? | How much can a manager spend on a one-way fare? |
| 0.903 | same answer | Can I expense lounge access? | Is airport lounge access reimbursable? |
| 0.871 | same answer | How many days ahead must I book? | What's the minimum notice for booking a flight? |

| threshold | facts guard | right hits | false hits (wrong answer) | missed |
|---|---|---|---|---|
| 0.85 | no | 6 | 6 | 0 |
| 0.85 | yes | 6 | 0 | 0 |
| 0.90 | no | 5 | 6 | 1 |
| 0.90 | yes | 5 | 0 | 1 |
| 0.95 | no | 1 | 4 | 5 |
| 0.95 | yes | 1 | 0 | 5 |

Raising the threshold does not fix it: at 0.95 the cache serves four wrong answers and one right one, because a
one-word change ("over" → "under") barely moves an embedding. The facts guard (numbers, airport codes, traveller ids,
grades, cabins, over/under must match) removed every false hit. **Caveat:** the guard's word list and the 12 pairs
were written by the same person, the ep13 overfitting lesson again. Its first version missed "staff-grade" vs
"staff grade" and "managers" vs "manager".

**Provider prompt caching** (`ep19 prefix`): Anthropic `cache_control` on a 17,9xx-token system prefix (every
markdown policy + the timetable) through OpenRouter, 6 questions each way, streamed, `reasoning` off. Costs are what
OpenRouter's `usage.cost` reported:

| prompt | calls | tokens in / call | written | read from cache | median TTFT | median total | median cost / call | total cost |
|---|---|---|---|---|---|---|---|---|
| no cache | 6 | 17,918 | 0 | 0 | 1.20 s | 1.67 s | $0.001843 | $0.01107 |
| cache_control | 6 | 17,918 | 17,896 | 89,480 | 1.24 s | 1.76 s | $0.000245 | $0.00346 |
| cache_control, timestamp first | 2 | 17,925 | 35,814 | 0 | 1.05 s | 1.31 s | $0.002278 | $0.00456 |

(cache_control medians leave out the first call, which wrote the cache for $0.002270.) A cached call costs 7.5x
less. **Time did not improve** at this size: TTFT stayed 1.0–1.7 s either way, so the network and queueing, not the
prefill of 18k tokens, set Haiku's first-token time here. Don't promise "faster" on camera; promise cheaper. The last
row is the classic bug: the current time at the top of the system prompt changes the prefix on every call, so every
call pays the 1.25x write price and nothing is ever read.

**The KV cache** (`ep19 kv`), from each model's `config.json`, fp16, a 16 GB T4 with 1.5 GB kept back:

| model | weights | KV per token | KV per user at 8k | users at 8k | users at 32k |
|---|---|---|---|---|---|
| Qwen2.5-0.5B-Instruct | 1.0 GB | 12 KB | 0.09 GB | 144 | 36 |
| Qwen2.5-1.5B-Instruct | 3.1 GB | 28 KB | 0.22 GB | 52 | 13 |
| Qwen2.5-3B-Instruct | 6.2 GB | 36 KB | 0.28 GB | 29 | 7 |
| Qwen2.5-7B-Instruct | 15.2 GB | 56 KB | 0.44 GB | 0 | 0 |
| same 7B without GQA (28 KV heads, not 4) | 15.2 GB | 392 KB | 3.06 GB | 0 | 0 |

`2 × layers × kv_heads × head_dim × 2 bytes` per token. Grouped-query attention is why the 7B needs 56 KB per token
and not 392 KB; the 7B in fp16 does not fit on a T4 at all. (Qwen2.5-3B is under the Qwen Research licence, not
Apache, so ep20 uses the 1.5B.)

## ep20: our own model on a free Kaggle T4 (vLLM) — NOT MEASURED YET

**Blocked by Kaggle's GPU queue, not by the code.** Both GPU kernels were pushed at 19:00 and 19:23 IST on 26 Dec
(`cybiqonai/yatradesk-vllm-t4-spike`, `cybiqonai/yatradesk-vllm-t4-bench`, `NvidiaTeslaT4`, internet on) and sat
`QUEUED` for 2.5 hours. A third push failed with "Maximum batch GPU session count of 2 reached". A CPU-only probe
kernel pushed at the same time ran and finished within a minute, so the account, the token and the CLI work; only
the GPU queue didn't move. At 21:35 IST we deleted the spike kernel (the benchmark now carries the spike's
fallback plan) and left `cybiqonai/yatradesk-vllm-t4-bench` queued.

**So there is no vLLM-on-T4 verdict yet.** What we know without running it: the T4 is compute capability 7.5,
fp16 only (no bf16), and FlashAttention 2 needs 8.0, so the question is whether vLLM's other attention backends
serve on it. The kernel answers that itself, in order: the newest vLLM with its default backend, then
`TRITON_ATTN`, then `FLEX_ATTENTION`, then vLLM 0.30.0, 0.20.0 and 0.10.2, recording each failure's log tail. If
none serves, the plan is llama.cpp's server (CUDA build) or SGLang, which this kernel does not try.

What is built and tested ($0, in tag ep20):
- `kaggle/bench_src.py` → `scripts/make_kaggle_bench.py` → `kaggle/bench/bench.py`: one file with our `gateway.py`
  (base64) and a ~1,500-token policy prefix inside. It serves Qwen2.5-1.5B-Instruct (Apache 2.0) with `--dtype half
  --max-model-len 4096 --gpu-memory-utilization 0.85` on one T4, then measures: users 1 / 4 / 16 / 64 with a shared
  prefix (TTFT p50/p95, tokens/s per user and in total, peak `vllm:kv_cache_usage_perc` → KV tokens per user, prefix
  cache hits), users 1 / 16 with a unique prefix, the same with `--no-enable-prefix-caching`, speculative decoding
  (`{"method": "ngram", "num_speculative_tokens": 4}` and a Qwen2.5-0.5B draft model, single user, a copy-heavy task
  and a free-writing task, acceptance from `vllm:spec_decode_*`), and ep18's gateway with the server as model A,
  killed after five calls.
- The benchmark functions were run on this VPS against a mock OpenAI-compatible server: load, single-user and the
  gateway demo all work (calls 6–8 fell back with "connection error", the breaker opened at call 8, calls 9–10
  skipped the dead server).
- `own_model.own_routes(url)` puts any vLLM endpoint in front of Haiku and Gemini. `python cli.py ep20 results`
  prints the tables from `docs/ep20-vllm-t4.json` once it exists.

**To finish ep20:** `kaggle kernels status cybiqonai/yatradesk-vllm-t4-bench`; when COMPLETE,
`kaggle kernels output cybiqonai/yatradesk-vllm-t4-bench -p runtime/kaggle-bench`, copy `results.json` to
`docs/ep20-vllm-t4.json` (and write `docs/ep20-spike.json` from its `install` / `verdict` / failed runs), run
`python cli.py ep20 results` and paste the tables here. Expected GPU time: about 30–60 min if the newest vLLM
serves, up to about 2 h if it walks the whole fallback list.

## ep21: backpressure, bulkheads and CQRS

`python cli.py ep21 load` (or `python loadtest.py`), `python cli.py ep21 drain`. The app is `app.py` on uvicorn (one
worker) with the mock model (0.2 s ± 30% per call); the mock "provider" takes 64 calls at once, so it serves about
320 a second. Open loop: requests leave every 2 ms whether or not the earlier ones came back, with a 10 s deadline
per request. 20 s per run, the client on the same 4 CPUs. Every run sent at its full target rate.

| scenario | mode | path | sent | ok | 429 | 503 | timeouts | error rate | p50 (ok) | p95 (ok) | p95 (all) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 500 req/s | naive | /book | 2,995 | 1,880 | 0 | 0 | 1,115 | 37.2% | 4,763 ms | 9,553 ms | 10,001 ms |
| 500 req/s | naive | /ask | 7,005 | 4,403 | 0 | 0 | 2,602 | 37.1% | 4,816 ms | 9,573 ms | 10,001 ms |
| 500 req/s | protected | /book | 2,995 | 2,415 | 580 | 0 | 0 | 19.4% | 382 ms | 451 ms | 445 ms |
| 500 req/s | protected | /ask | 7,005 | 2,922 | 4,083 | 0 | 0 | 58.3% | 442 ms | 504 ms | 490 ms |
| RAG hangs at 5 s, 200 req/s | naive | /book | 894 | 39 | 0 | 0 | 855 | 95.6% | 206 ms | 553 ms | 10,001 ms |
| RAG hangs at 5 s, 200 req/s | naive | /ask | 2,106 | 0 | 0 | 0 | 2,106 | 100.0% | - | - | 10,001 ms |
| RAG hangs at 5 s, 200 req/s | protected | /book | 894 | 894 | 0 | 0 | 0 | 0.0% | 209 ms | 438 ms | 438 ms |
| RAG hangs at 5 s, 200 req/s | protected | /ask | 2,106 | 0 | 1,850 | 256 | 0 | 100.0% | - | - | 2,464 ms |
| bulk import, 300 req/s | naive | /book | 1,195 | 1,195 | 0 | 0 | 0 | 0.0% | 1,705 ms | 3,269 ms | 3,269 ms |
| bulk import, 300 req/s | naive | /ask | 2,803 | 2,803 | 0 | 0 | 0 | 0.0% | 1,712 ms | 3,284 ms | 3,284 ms |
| bulk import, 300 req/s | naive | /ingest | 2,002 | 245 | 0 | 0 | 1,757 | 87.8% | 5,275 ms | 9,578 ms | 10,002 ms |
| bulk import, 300 req/s | protected | /book | 1,195 | 1,195 | 0 | 0 | 0 | 0.0% | 201 ms | 259 ms | 259 ms |
| bulk import, 300 req/s | protected | /ask | 2,803 | 2,799 | 4 | 0 | 0 | 0.1% | 285 ms | 396 ms | 396 ms |
| bulk import, 300 req/s | protected | /ingest | 2,002 | 644 | 1,358 | 0 | 0 | 67.8% | 1 ms | 3 ms | 5 ms |

(The RAG rows count only requests sent after the fault was switched on.)

What it shows:
- **Overload:** with no limit, nobody gets a good answer. The invisible queue grew by ~180 requests a second until
  37% timed out, and the ones that "worked" took 4.8 s (p50). The protected app answered 15% fewer (5,337 against
  6,283), but in 0.4–0.5 s, and told the other 4,663 "429, retry after 1 s" within milliseconds. The naive app's
  model made **8,573 calls** for its 6,283 answers: 2,290 for clients who had already given up.
- **RAG hangs:** with one shared pool, the hung searches held every model slot, and booking, which never touches RAG,
  went from fine to 95.6% timeouts. With bulkheads booking didn't notice (0 errors, p95 438 ms); /ask failed fast
  with 503 (search timeout, 2 s) and then 429 once its own pool was full.
- **Bulk import:** inline ingestion took 50 model slots of 64, so every question waited 1.7 s, and 88% of the imports
  timed out at the client while the server went on indexing them (1,159 indexed, 245 acknowledged: a client that
  retries would index them twice). With the write path split off (CQRS), questions stayed at 201–285 ms, /ingest
  answered 202 in 1 ms, and the queue (500 deep) said 429 when full. The price is lag: 144 documents were indexed and
  496 still queued when the test ended, so a new policy is searchable seconds-to-minutes later, not at once.

**Graceful shutdown** (`ep21 drain`): SIGTERM 0.7 s into a four-step run (0.5 s a step) → the handler called
`control.request_drain("SIGTERM")` → `GraphDrained` at 1.01 s after `['search', 'hold']`, with `next: ['pay']` in the
checkpoint → `graph.invoke(None, config)` finished `['search', 'hold', 'pay', 'email']`.

## ep22: deploy with FastAPI + Docker

`docker compose --profile app up -d --build`, `python cli.py ep22 inspect | restart | sigterm`.

- **The image** (`ep22 inspect`): 82 MB of content (379 MB on disk with the shared `python:3.12-slim` layers),
  user `yatra` (uid 10001), read-only root file system (`touch /app/x` → "Read-only file system"), 512 MB memory
  limit, healthcheck `urllib.request.urlopen('http://127.0.0.1:8000/health')` (healthy). `/app` holds 11 Python
  files and `data/seed.json`: `.dockerignore` starts with `*`, so `.env` can't get in. The key comes from compose's
  environment at run time. The first build took about 2 minutes.
- **A booking across a restart** (`ep22 restart`, 2 real model calls, about $0.0006): `POST /bookings` for T-05 in
  1.5 s → `waiting_for_approval` (hold H-219, JG-185 saver ₹3,160) → `docker compose restart app` → healthy again in
  6.9 s → `GET` still `waiting_for_approval` → approve in 3.1 s → `done`, PAY-112 ₹3,160, one hold in Postgres.
- **SIGTERM mid-booking** (`ep22 sigterm`): `docker compose stop` 0.6 s into a booking stopped the container in
  1.9 s, and the request still got its answer: `in_progress`, steps `['parse']`, next `['search']`. After
  `up -d` (healthy in 5.7 s), `POST /bookings/{id}/resume` carried on to `waiting_for_approval`.

## ep23: the saga pattern

`python cli.py ep23 run [--fail-email] [--flaky-email 2] [--functional]`, `python cli.py ep23 crash [--no-keys]
[--functional]`. No model calls, $0.

| run | log | what really happened, in order |
|---|---|---|
| happy path | search JG-185 saver ₹3,160 → hold H-1 → charge PAY-2 → email sent | hold, charge, email |
| email fails for good (554) | … → `email FAILED: mail server rejected …` → refund RF-3 ₹3,160 → release H-1 | hold, charge, refund, release |
| email times out twice | `RetryPolicy(retry_on=Transient)` retried it, booked | hold, charge, email |
| Functional API, email fails | `except StepFailed:` refund, release | hold, charge, refund, release |

**The crash** (`ep23 crash`): a child process books Kavya's trip with `YATRA_CRASH_AFTER=charge` and calls
`os._exit(1)` right after the payment row is written, before the node returns, so the checkpoint has no record of
the charge. A second process resumes the same thread from Postgres:

| version | after the crash | checkpoint's next step | resumed | payments in Postgres |
|---|---|---|---|---|
| graph, idempotency keys | 1 hold, 1 payment | `['charge']` | `charge: PAY-108 (repeated)`, email sent | **1** |
| graph, no keys | 1 hold, 1 payment | `['charge']` | `charge: PAY-110`, email sent | **2** (₹3,160 charged twice) |
| Functional API, keys | 1 hold, 1 payment | (tasks) | task bodies run: `['charge', 'email']`, payment `repeated: True` | **1** |

The Functional API's warning, seen: `search` and `hold` returned their saved results without running, `charge`
(started, never finished) ran again from its first line.

## API differences from the research, checked in the installed source

- **`add_node(timeout=...)`** (langgraph 1.3.6) takes a float, a `timedelta` or `TimeoutPolicy(run_timeout=,
  idle_timeout=, refresh_on="auto"|"heartbeat")`. **Async nodes only**: a sync node with a timeout raises
  `ValueError` at compile time. The error is `NodeTimeoutError`, which is deliberately *not* a `TimeoutError`, so the
  default retry policy retries it. `set_node_defaults(retry_policy=, timeout=, error_handler=, cache_policy=)` sets
  them for every node.
- **`error_handler=`** is a node function that can take a `NodeError` (`.node`, `.error`) argument and return a
  `Command`. It runs after the node's retries are used up. A handler that fails itself fails the run. Pass
  `destinations=` on the failing node if you want the reroute drawn.
- **`RetryPolicy(jitter=True)` adds `random.uniform(0, 1)` seconds**, an absolute second, whatever the interval:
  our 0.1 s retries took up to 1.1 s each (the "A hangs" row took 2.8 s, not ~1.2). `ModelRetryMiddleware`'s jitter
  is ±25% of the delay. Ours is full jitter, `uniform(0, base·2ⁿ)`.
- **`RunControl`** is in `langgraph.runtime`: `invoke(..., control=RunControl())`, `control.request_drain(reason)`
  from any thread, then `GraphDrained` (in `langgraph.errors`, a `GraphBubbleUp`) at the next superstep boundary,
  with the checkpoint saved. One `RunControl` per run.
- **`ModelFallbackMiddleware(first_model, *more, fallback_on=(Exception,))`**: `fallback_on` also takes a predicate.
  It strips provider-specific cache settings from the request before trying a fallback model.
  **`ModelRetryMiddleware(max_retries=2, retry_on=..., on_failure="continue", backoff_factor=2.0, initial_delay=1.0,
  max_delay=60.0, jitter=True)`**: the default `on_failure="continue"` returns an `AIMessage` with the error instead of
  raising, so a failed call looks like an answer unless you pass `on_failure="error"`.
- **`ChatOpenAI` retries twice by itself** (`max_retries=None` → the OpenAI SDK's default of 2). Under
  `ModelRetryMiddleware(max_retries=2)` one failing call became **9 HTTP requests in 4.2 s**; with `max_retries=0`,
  3 requests in 0.3 s (counted with an httpx event hook).
- **Functional API**: `@entrypoint(checkpointer=...)` functions can take `config` to read the `thread_id`;
  `invoke(None, config)` resumes. `@task` results are saved per call.
- **OpenRouter + Anthropic caching**: `cache_control` goes on a content block of the system message
  (`content=[{"type": "text", "text": ..., "cache_control": {"type": "ephemeral"}}]`). The stream's last chunk
  reports `prompt_tokens_details.cached_tokens` and `cache_write_tokens`, and `usage.cost` if you send
  `"usage": {"include": true}`. Haiku 5.5's minimum cacheable prompt is 512 tokens (Claude docs).
- **uvicorn's shutdown order**: on SIGTERM it stops accepting, waits for in-flight requests (up to
  `--timeout-graceful-shutdown`), and only then runs the lifespan shutdown. A drain hooked on lifespan shutdown
  comes too late, so `app.create_app(on_sigterm=...)` chains its own SIGTERM handler in front of uvicorn's.
- **LangGraph Platform**: we deploy LangGraph as a library inside our own FastAPI image (MIT). `langgraph-api`
  (LangSmith Agent Server) is Elastic-2.0 and needs a licence key to self-host in production (research §3).

## Bugs and surprises worth keeping on camera

1. **"Event loop is closed"** (ep18 live). The first version ran each case in its own `asyncio.run()`, and the
   `AsyncOpenAI` client kept connections on the first loop. One event loop for the whole run.
2. **Stacked retries: 3 became 9** (ep18). Turn off the SDK's own retries before adding yours.
3. **LangGraph's jitter is a whole second** (ep18): read the source before you trust "jitter=True".
4. **The semantic cache's wrong answers scored higher than its right ones** (ep19): 0.995 for over/under 4 hours.
5. **Prompt caching made calls 7.5x cheaper and no faster** (ep19). And the timestamp at the top of the prompt.
6. **The load tester was the bottleneck** (ep21). With httpx and a 4,000-connection pool, the client sat at 100% CPU
   with 7,262 open connections while the server idled at 0.9%: we were measuring httpx's pool. `loadtest.post()` is
   a 15-line HTTP/1.1 client with one connection per request.
7. **httpx's timeout is per phase, not per request** (ep21): requests took 25 s with `timeout=10` and never timed
   out. `asyncio.wait_for` around the whole request.
8. **The naive server kept working for clients who had left** (ep21): 8,573 model calls for 6,283 answers, and 779
   requests still waiting after the test ended.
9. **The drain hook that never drained** (ep22): uvicorn runs lifespan shutdown after in-flight requests finish.
10. **A crash right after the payment charged twice without keys** (ep23), and the checkpoint said `next: ['charge']`
    in both cases: the checkpoint tells you where to resume, the key makes resuming safe.

## Spend

OpenRouter `usage_daily` was $0.6675 when M4 started and $0.6881 at the end: **$0.021** (the key is shared with
other jobs, so this is an upper bound). By episode: ep18 about $0.0002 (7 live calls + one Gemini fallback), ep19
$0.0196 (14 prefix-caching calls on an 18k-token prompt, plus 1 probe pair of $0.0007), ep22 about $0.0015
(3 bookings, 2 model calls each), ep20, ep21 and ep23 $0 (Kaggle is free; the load test and the saga use no model).
`blender-scene/spike/budget.py` ran before every batch and never came near $2.50. Kaggle GPU used: 0 h (queued).

## Things to know for filming

- ep18, ep19 (`exact`, `semantic`, `kv`), ep21, ep23 `run` cost $0 and need no key. ep19 `prefix` costs about $0.02.
- Start Postgres (`docker compose up -d postgres`) for ep22 and `ep23 crash`. ep22 also needs
  `docker compose --profile app up -d --build`; stop it with `docker compose --profile app down` when done.
- ep21's load test takes about 3 minutes for all six runs. Close other heavy programs: the client and the server
  share the CPUs, and the client must keep up its rate (the tables say it did, at 500, 200 and 300 req/s).
- ep21 numbers depend on the mock's latency and pool sizes, which we chose. They show the shape (unbounded queue →
  everyone slow; bounded → fast answers + fast 429s), not a capacity figure for a real provider.
- Prompt-cache entries live 5 minutes: run `ep19 prefix` in one go.
- ep20 can't be filmed until the Kaggle run has happened (above).

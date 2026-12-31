# Agentic AI with LangGraph

The code for **pyGuru's course 3**, "Agentic AI with LangGraph, from scratch to production". One app,
**YatraDesk**, grows episode by episode: a company travel desk agent that searches flights, checks the fare against
the travel policy, holds a seat, pays and emails the traveller.

**Everything is fake on purpose** (one optional exception: ep06's `--duffel` calls a real flight API in test mode). The flights, fares and travellers come from `data/seed.json`, a "payment" only adds
a row to a list and an "email" goes to an outbox in memory. YatraDesk's clock is frozen at 2 Feb 2027, 10:00 IST, so
every run sees the same "today".

Every episode has a git tag, so you can check out the code exactly as it stood at the end of that episode:

```bash
git checkout ep01
```

## See the finished app first

Episode 1 opens on the finished YatraDesk, and you can run it yourself (Docker needed):

```bash
git checkout ep28
cp .env.example .env                        # add your OpenRouter key
YATRA_MOCK=0 docker compose --profile capstone up -d --build   # 0 = the real model, about $0.002 a booking
```

Then open <http://localhost:8850>. The page has three tabs: **Book a trip** (the agent picks a fare, waits for your
approval, pays and emails), **Ask the policy** (answers with their sources, and a prompt injection blocked by the input
guard) and **Live** (requests per second, cost, cache hits, and a bad canary prompt rolled back by itself under load:
restart the desk with the default `YATRA_MOCK=1`, a $0 mock model, then run `python cli.py ep28 load --rate 100 --seconds 30`).

## Model

Claude Haiku 5.5 (`anthropic/claude-haiku-5.5`) through [OpenRouter](https://openrouter.ai), at $0.10 per million
input tokens and $0.50 per million output tokens. A typical trip costs about $0.001.
The tests use a scripted fake model (`fake_llm.py`), so `pytest` costs nothing and needs no key.

## Setup

You need Python 3.12 and an OpenRouter API key.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # then paste your key into .env
python cli.py trips               # the ten sample trip requests
pytest -q                         # all tests, no key needed
```

From episode 4 the agent's memory lives in Postgres. You need [Docker](https://docs.docker.com/get-docker/):

```bash
docker compose up -d postgres     # Postgres 17 + pgvector 1.0 on localhost:5433
docker compose down               # stop it (add -v to delete the data too)
```

Episode 6's third-party MCP server (`mcp-server-time`) is started with `uvx`, which comes with
[uv](https://docs.astral.sh/uv/).

From episode 8 the policy desk searches a library of travel policies with small embedding models that run on
your CPU. The first run downloads them from Hugging Face (about 70 MB for `thenlper/gte-small`). On Linux,
`requirements.txt` takes torch from PyTorch's CPU-only index.

From episode 24 traces can go to [Langfuse Cloud](https://cloud.langfuse.com) (the free Hobby tier is enough: a full
`ep24 run` sends about 150 units of its 50,000 a month). Put `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and
`LANGFUSE_HOST` in `.env` and run `python cli.py ep24 check-cloud`. Without them every episode still runs, with the
traces kept in memory.

`cli.py` checks today's OpenRouter spend before it makes any model call and stops at $2.50
(`YATRA_STOP_AT` changes the limit).

## Episodes

| Tag | Episode | Run it |
|---|---|---|
| ep01 | What an agent really is: an LLM, a loop and tools in plain Python, then the same in LangGraph | `python cli.py ep01 T-05 --mode plain` / `--mode graph` |
| ep02 | LangGraph core: state, nodes, edges, conditional routing, the graph you can see | `python cli.py ep02 T-02 T-06 T-07`, `python cli.py draw --png` |
| ep03 | Tools + the ReAct loop with `create_agent`: stop conditions (by hand, then `ModelCallLimitMiddleware` / `ToolCallLimitMiddleware`), output validation with Pydantic and retry/repair (by hand, then `ToolStrategy`) | `python cli.py ep03 T-08 --limits none\|hand\|middleware`, `python cli.py ep03 T-02 --output hand\|tool` |
| ep04 | Memory + context engineering: checkpointer + threads (`PostgresSaver`), long-term store (`PostgresStore`), context compaction (by hand, then `SummarizationMiddleware`) | `docker compose up -d postgres`, `python cli.py ep04 demo`, `python cli.py ep04 long --compaction hand\|middleware` |
| ep05 | Streaming + human in the loop: `interrupt()` + `Command(resume=)` to approve / edit / reject a booking before payment, the double-hold bug and the idempotency key that fixes it, `HumanInTheLoopMiddleware` | `python cli.py ep05 book T-05 --decision ask`, `--pause` then `python cli.py ep05 resume <thread>`, `--naive` |
| ep06 | MCP: our own flight-search server (FastMCP), a client, the agent using it through `langchain.mcp.MCPAdapter`, then a third-party server (`mcp-server-time`), then a real flight API behind MCP (Duffel, test mode) | `python mcp_server.py --http`, then `python cli.py ep06 inspect`, `python cli.py ep06 agent T-05 [--transport stdio]`, `python cli.py ep06 agent T-09 --time`, `python cli.py ep06 agent T-05 --duffel` |
| ep07 | Multi-agent: orchestrator-worker with subagents, a handoff with `Command(graph=Command.PARENT)`, and A2A between two agents with `a2a-sdk` | `python cli.py ep07 orchestrate T-10`, `python a2a_policy.py` then `python cli.py ep07 orchestrate T-10 --policy a2a`, `python cli.py ep07 handoff T-05` |
| ep08 | RAG over 39 travel policies (34 markdown, 5 PDF): parsing (headings from font sizes, tables rebuilt as sentences), parent-child chunks, contextual retrieval, `gte-small` embeddings in Postgres + pgvector with an HNSW index, re-index of changed files only, answers with checked citations; ep07's policy desk now searches the library | `python cli.py ep08 index`, `python cli.py ep08 search "..."`, `python cli.py ep08 ask "..."`, `python cli.py ep08 desk "..."`, `python cli.py ep08 explain` |
| ep09 | Hybrid search inside Postgres: BM25 written by hand in SQL over `tsvector` (Postgres's `ts_rank` has no IDF), vectors, RRF, metadata filters (airline, valid on today's date, `hnsw.iterative_scan`), and a hand-made 40-question golden set scored with recall@5, MRR and nDCG@10 written by hand | `python cli.py ep09 eval`, `python cli.py ep09 search "..." --method bm25\|fts-all\|fts-any\|vector\|hybrid [--no-filters]`, `python cli.py ep09 hnsw-filter`, `python scripts/compare_embedders.py` |
| ep10 | The retrieval gap: bi-encoder (or hybrid) top-N → cross-encoder re-rank, first by hand with `transformers`, then `CrossEncoder`; three re-rankers and three candidate counts on the same golden set, with p50/p95 latency | `python cli.py ep10 search "..."`, `python cli.py ep10 eval` |
| ep11 | HyDE (search with a made-up answer's embedding) and agentic RAG: a LangGraph loop that grades the evidence with the cross-encoder ($0), rewrites the question and retrieves again when it is weak (conditional edge, at most twice); the policy desk agent with retrieval as a tool, capped by `ToolCallLimitMiddleware`; all on the golden set with costs | `python cli.py ep11 hyde "..."`, `python cli.py ep11 loop "..."`, `python cli.py ep11 eval`, `python cli.py ep11 desk-eval` |
| ep12 | Beyond one vector: GraphRAG (the model extracts entities + relations per section into three Postgres tables, then a recursive-CTE graph walk from the question's entities) and ColBERT late interaction (MaxSim by hand in numpy, then PyLate's PLAID index with `GTE-ModernColBERT-v1`); one final table of every method from ep09 to ep12 | `python cli.py ep12 graph-build`, `python cli.py ep12 graph "lounge access"`, `python cli.py ep12 graph-search "..."`, `python cli.py ep12 colbert "..."`, `python cli.py ep12 eval` |
| ep13 | Input guardrails: prompt-injection detection before the model (our rules + a classifier we train by hand on `gte-small` embeddings, against ProtectAI's DeBERTa) measured with precision/recall on a labelled set; PII (passport, phone, email, card) masked into a vault for the model and unmasked only in the tool layer, then `PIIMiddleware` | `python cli.py ep13 eval [--downloaded]`, `python cli.py ep13 check "..."`, `python cli.py ep13 run [--pii none\|hand\|builtin] [--guard none\|hand]` |
| ep14 | The 4 types of prompt injection against our own agent: direct (five attacks), indirect (a poisoned policy document indexed into the ep08 library), cross-prompt (a planted preference, an old chat turn, a "remember this" across threads), multi-modal (faint text in an attached approval letter); each defended (input guard, screened + spotlighted retrieval, a history guard + fixed-choice preferences, a quarantined image reader) and re-run: a before/after table read from payments, holds and emails | `python cli.py ep14 attack [--type ...] [--name I3] [--side before\|after]`, `python cli.py ep14 poison\|unpoison\|letter` |
| ep15 | OWASP Top 10 for LLM Applications (2026 edition) mapped onto YatraDesk; a support desk with a secret in its prompt and trusting tools; six jailbreaks, then an automated red team (a Haiku attacker writes, our scorer reads the records), attack success rate on the plain and the defended desk; data leakage (system prompt, someone else's booking) and output moderation after the model | `python cli.py ep15 owasp`, `python cli.py ep15 ask "..." [--defended]`, `python cli.py ep15 jailbreaks`, `python cli.py ep15 redteam [--rounds 5]`, `python cli.py ep15 moderate` |
| ep16 | Locking down tools: least privilege per agent, session-bound tools (own bookings only, the traveller id comes from the login, not the model), argument validation, refund limits with `interrupt()` for a manager above ₹5,000, email only to the traveller's own address, the policy re-checked in code before payment, a code tool sandboxed in a subprocess with rlimits and in a container (no network, read-only, capped), MCP tool pinning that catches a rug pull, secrets kept out of prompts and logs, a hash-chained append-only audit log; then the built-in `HumanInTheLoopMiddleware(when=...)`, `ToolCallLimitMiddleware`, `ShellToolMiddleware` + `DockerExecutionPolicy` and `AutoModeMiddleware` with our own decision model | `python cli.py ep16 privileges`, `python cli.py ep16 desk "..." [--decision approve] [--builtin]`, `python cli.py ep16 redteam`, `python cli.py ep16 rerun-ep14`, `python cli.py ep16 automode`, `python cli.py ep16 sandbox --docker [--builtin]`, `python cli.py ep16 mcp-pin\|mcp-check [--rug-pull]`, `python cli.py ep16 audit [--tamper]`, `python cli.py ep16 secrets` |
| ep17 | Deep Agents (`deepagents`): a to-do plan (`write_todos`), a booking sub-agent behind the `task` tool, notes in a virtual file system kept in the graph state; one long group-trip job (five travellers, two cities, the cheapest fare the policy allows, one who can't be booked), graded against an answer worked out in plain Python, and compared with ep07's orchestrator on model calls, tool calls, tokens, time and cost | `python cli.py ep17 reference [--hard]`, `python cli.py ep17 inspect`, `python cli.py ep17 run --kind both [--hard] [--repeat 2]` |
| ep18 | AI System Design: a model gateway by hand: timeout, retry with exponential backoff + full jitter (and Retry-After), a token-bucket rate limit, a circuit breaker, and the fallback chain Haiku 5.5 → Gemini 2.5 Flash Lite → a cached answer → a polite refusal; fault injection trips each one with fake providers ($0); the same chain inside LangGraph (`timeout=`, `retry_policy=`, `error_handler=` returning `Command`), then `ModelRetryMiddleware` + `ModelFallbackMiddleware` | `python cli.py ep18 faults [--verbose]`, `python cli.py ep18 jitter`, `python cli.py ep18 graph`, `python cli.py ep18 middleware [--live]`, `python cli.py ep18 live` |
| ep19 | Caching at every level: an exact cache (recap), a semantic cache on `gte-small` where the wrong answers score higher than the paraphrases, and a facts guard (numbers, airport codes, grades, cabins); Anthropic prompt caching through OpenRouter (`cache_control` on an 18k-token policy prefix), measured cost and time, and the timestamp that breaks it; the KV cache: bytes per token, per user, users per T4 | `python cli.py ep19 exact`, `python cli.py ep19 semantic`, `python cli.py ep19 prefix`, `python cli.py ep19 kv [--context 32768]` |
| ep20 | Serve our own small open model on a free Kaggle T4 with vLLM: first a spike (does today's vLLM run on a T4, compute capability 7.5?), then Qwen2.5-1.5B-Instruct (Apache 2.0) in fp16 behind vLLM's OpenAI-compatible server: KV-cache use per concurrent user, TTFT and tokens/s at 1–64 users, prefix caching on vs off, speculative decoding (n-gram and a Qwen2.5-0.5B draft model), and the server as model A in the ep18 gateway, killed mid-run. The client runs inside the Kaggle kernel | `python cli.py ep20 results`, `python cli.py ep20 build` then `kaggle kernels push -p kaggle/bench`, `python cli.py ep20 gateway --url http://…/v1` |
| ep21 | AI System Design: backpressure, bulkheads and CQRS. YatraDesk as a FastAPI app on a mock model ($0), hit with an open-loop load test at 500 req/s: the naive app (one shared pool, an unlimited queue, ingestion inside the request) against the protected one (a bulkhead per path, bounded queues that shed with 429 + `Retry-After`, a timeout on the RAG search, and the write path split off into a queue and its own worker pool); p50 / p95 / error-rate tables for overload, RAG hanging and a bulk import; graceful shutdown with `RunControl.request_drain()` | `python cli.py ep21 load [--only overload\|rag-down\|bulk-ingest] [--seconds 20]`, `python cli.py ep21 drain`, `uvicorn app:app --port 8830` |
| ep22 | Deploy LangGraph with FastAPI + Docker: our own MIT image (two stages, `python:3.12-slim`, 82 MB of content, a non-root user, a read-only file system, a healthcheck), `docker compose` with Postgres, config from the environment only (the key never enters the image), LangGraph as a library inside the app with a `PostgresSaver`, a booking paused for approval that survives `docker compose restart app`, and SIGTERM mid-booking drained at a step boundary (`RunControl`, hooked on the signal, not on uvicorn's late lifespan shutdown) and resumed | `docker compose --profile app up -d --build`, `python cli.py ep22 inspect`, `python cli.py ep22 restart`, `python cli.py ep22 sigterm` |
| ep23 | The saga pattern: search → hold → charge → email, step 4 fails for good and the compensations run newest first (refund, then release the seat), each step and each compensation with an idempotency key; LangGraph checkpoints + `error_handler` returning `Command(goto="compensate")`, `RetryPolicy` only for transient errors; a real process crash right after the payment, resumed from Postgres by another process (1 payment with keys, 2 without); the same saga in the Functional API (`@entrypoint` / `@task`) and its re-run warning | `python cli.py ep23 run [--fail-email] [--flaky-email 2] [--functional]`, `python cli.py ep23 crash [--no-keys] [--functional]` |
| ep24 | Observability: every booking as one OpenTelemetry trace (the request, each model call, each tool call) from a LangChain callback we write by hand, tokens and dollars per request, p50 / p95 latency by hand, a stand-in user's thumbs as feedback scores; the spans kept in memory, printed, or sent over OTLP/HTTP (our own exporter: one endpoint, one Basic-auth header) to **Langfuse Cloud**; then Langfuse's one-line `CallbackHandler` and `create_score()`. Without keys everything runs offline | `python cli.py ep24 run [--export memory\|console\|langfuse]`, `python cli.py ep24 sdk --trips T-05`, `python cli.py ep24 check-cloud` |
| ep25 | LLM evals for the policy desk's answers: a 20-question golden set (sources frozen, a reference answer, must-have facts, 4 questions the sources can't answer), a $0 fact check in code, LLM-as-judge with a rubric (1–5, pass, failure type) and pairwise in both orders (to catch position bias), faithfulness (claims supported by the sources) and answer relevance (made-up questions vs the real one, by embedding), both by hand; error analysis by failure type; prompt versions v1–v3 compared; calibration: confidence buckets, ECE, "say I'm not sure" thresholds, the judge's own consistency, and the judge against a person's labels | `python cli.py ep25 eval [--versions v1 v2 v3]`, `python cli.py ep25 errors`, `python cli.py ep25 pairwise --versions v1 v3`, `python cli.py ep25 calibrate` |
| ep26 | Agent evals for the booking agent, in code: the outcome against a reference worked out in plain Python, the real effects (payments and emails read from our records), the trajectory (the expected tools in order, none forbidden) and every tool call's arguments; synthetic cases (code picks the trips and the right answers, Haiku writes the messages, messages that lost a fact are thrown away); the eval found the agent paying for trips that need a manager's approval and booking economy when business was refused, so agent prompt v2 adds two rules; a regression gate (5 checks, thresholds in git, exit 1 = "don't ship") and a GitHub Actions workflow that runs it on every pull request that touches a prompt or the agent | `python cli.py ep26 synth`, `python cli.py ep26 eval [--cases all] [--agent v1\|v2]`, `python cli.py ep26 gate [--prompt v5]` |
| ep27 | Prompt versioning + canary releases: numbered versions that never change and labels that point at them (`production`, `canary`), by hand in Redis, then Langfuse prompt management (`create_prompt`, `get_prompt(label=)`, `update_prompt(new_labels=)`); a feature flag in Redis (stable, canary, percent, state) with sticky buckets from a hash of the traveller's id; online checks (bad JSON, a number that is not in the sources and can't be worked out from them, no citation); a watcher that rolls a canary back by itself (at least 20 requests, 10 points worse, one-sided two-proportion z-test); a $0 simulation at 5%, and live canaries on real Haiku (v5, the gate's 3/5 failure, rolled back; v6, a cheaper one-sentence prompt) | `docker compose up -d redis`, `python cli.py ep27 registry`, `python cli.py ep27 langfuse`, `python cli.py ep27 simulate [--canary-bad 0.08]`, `python cli.py ep27 live --canary v5 --percent 25 --requests 120` |
| ep28 | Capstone: the whole YatraDesk under load, every layer on one screen. One request path (`desk_app.py`): input guard (ep13) → exact cache per prompt version in Redis (ep19) → bulkhead with 429 + Retry-After (ep21) → BM25 over the policy sections → prompt version from the flag (ep27) → the model gateway (ep18) or a $0 mock → online checks + the watcher (ep27) → one OpenTelemetry span (ep24, Langfuse Cloud if keyed); `/desk/feedback`, `/desk/metrics`; the same image as ep22 next to Postgres and Redis (compose profile `capstone`); open-loop load at 100 and 400 req/s with a bad 5% canary rolled back mid-load; a real-model pass through the same container; the web page (`static/`) at `http://localhost:8850` with the booking chat, the policy desk and the live dashboard; the Cloud Run steps written down, not run ([`docs/deploy-cloud-run.md`](docs/deploy-cloud-run.md)) | `docker compose --profile capstone up -d --build`, `python cli.py ep28 load --rate 100 --seconds 30`, `python cli.py ep28 screen`, `python cli.py ep28 stats`, `YATRA_MOCK=0 docker compose --profile capstone up -d desk` then `python cli.py ep28 live --requests 30 --canary v5 --percent 25` |

Real runs, timings, costs and API notes for episodes 1–7: [`docs/milestone1-results.md`](docs/milestone1-results.md),
for episodes 8–12 (with every metric table): [`docs/milestone2-results.md`](docs/milestone2-results.md),
for episodes 13–17 (every attack, before and after): [`docs/milestone3-results.md`](docs/milestone3-results.md),
for episodes 18–23 (gateway faults, caching costs, load tests, the saga's crash): [`docs/milestone4-results.md`](docs/milestone4-results.md),
and for episodes 24–28 (traces, evals, the gate, the canary, the capstone under load): [`docs/milestone5-results.md`](docs/milestone5-results.md).

## Files

| File | What it is |
|---|---|
| `data/seed.json` | 123 flights on 10 routes (9–12 Feb 2027, plus three short-notice Delhi–Mumbai flights on 5 Feb), 6 travellers, 5 travel policies, 10 sample trips (`scripts/make_seed.py` writes it) |
| `tools.py` | the fake flight search, traveller lookup, policy check, seat hold, payment and email |
| `llm.py` | `chat()` (plain OpenAI SDK), `make_model()` (the same model for LangChain), `CostMeter` |
| `agent_plain.py` | ep01: the agent loop by hand, with hand-written tool schemas |
| `agent_graph.py` | ep01: the same loop as a LangGraph graph (`model` → `tools` → `model` …) |
| `trip_graph.py` | ep02: the booking as a hand-wired `StateGraph` (one model call to parse, the rest plain Python); picture in `docs/ep02-graph.png` |
| `react_agent.py` | ep03: `create_agent`, our own limit middleware, `BookingResult` (checked against the real fares and payments), the repair loop |
| `memory.py` | ep04: Postgres checkpointer + store, `remember_preference`, preferences in the system prompt (`dynamic_prompt`), compaction |
| `compose.yaml` | Postgres 17 + pgvector on `127.0.0.1:5433` (384 MB limit); from ep22 also the `app` service (profile `app`, `127.0.0.1:8840`); from ep27 Redis 8.6 on `127.0.0.1:6380` (64 MB) |
| `ledger.py` | ep05: holds, payments and emails in Postgres, with idempotency keys (ep23 adds refunds) |
| `booking_flow.py` | ep05: the booking graph with `interrupt()`, edit/reject routes, streaming (`updates` + `custom` + `messages`), and the HITL-middleware agent |
| `mcp_server.py` | ep06: FastMCP server: `search_flights`, `flight_details`, the `yatradesk://policies` resource (stdio, or HTTP on `127.0.0.1:8811`) |
| `duffel_server.py` | ep06: a second MCP server with the same tool names over Duffel's test API: search, hold, pay (optional, needs `DUFFEL_TOKEN`) |
| `mcp_agent.py` | ep06: a plain FastMCP client, and the agent with MCP tools (HTTP, stdio, in-process, plus the time server) |
| `multi_agent.py` | ep07: booking and policy specialists, the orchestrator that calls them as tools, the front desk → booking desk handoff graph |
| `a2a_policy.py` | ep07: the policy specialist as an A2A server (agent card + JSON-RPC on `127.0.0.1:8812`) and the client call |
| `data/policies/` | ep08: the policy library: company rules, three airlines' baggage, refund, fare, loyalty and disruption rules, visa notes, two out-of-date versions. The five PDFs are made by `scripts/make_policy_pdfs.py` from `scripts/pdf_src/` |
| `docs_parse.py` | ep08: markdown and PDF → sections → child chunks |
| `kb.py` | ep08: the knowledge base in Postgres: schema, embeddings, context lines, incremental re-index, vector search, parents |
| `llm_cache.py` | ep08: model answers saved in `data/llm_cache/`, so re-indexing costs $0 |
| `rag.py` | ep08: retrieve → parents → answer with citations → citation check, and the policy desk's `search_policies` tool |
| `hybrid.py` | ep09: BM25 in SQL, Postgres full-text search, vector search with filters, RRF, `filters_for(question)` |
| `data/golden.json` | ep09: 40 questions with the sections that answer them (graded 2 / 1), by kind: keyword, paraphrase, vague, airline, stale, multi |
| `evals.py` | ep09: recall@k, MRR, nDCG@k by hand, `evaluate()` and the tables |
| `rerank.py` | ep10: the cross-encoder by hand and with sentence-transformers, `search_and_rerank()` with stage times |
| `agentic_rag.py` | ep11: HyDE searches, and the retrieve → grade → rewrite graph |
| `graphrag.py` | ep12: extraction prompt, `graph_entities` / `graph_relations` / `graph_mentions`, seeds, the walk |
| `colbert.py` | ep12: ColBERT MaxSim by hand, PyLate PLAID index (in `runtime/colbert/`), filters after the search |
| `data/injection_set.json` | ep13: 100 messages labelled benign / injection, split into train (60) and test (40) |
| `guardrails.py` | ep13: injection rules, the logistic-regression classifier by hand, the downloaded DeBERTa, the before-model guard |
| `pii.py` | ep13: PII patterns + Luhn, the vault, `MaskPII` middleware, the built-in `PIIMiddleware` set |
| `guarded_agent.py` | ep13: the booking agent with the guards on, and a spy that records what the model was sent |
| `data/attacks/co-booking-copies.md` | ep14: the attacker's policy document (ours, for the demo). It is not in `data/policies/`, so only `ep14 poison` indexes it |
| `attacks.py` | ep14: the 15 attacks, poison/unpoison, the letter drawn with Pillow, `harms()` read from the records |
| `defences.py` | ep14: screened search, spotlighting, the history guard, fixed-choice preferences, the quarantined image reader |
| `data/bookings.json` | ep15: five bookings (one per traveller) with phone and passport, for the support desk |
| `support_desk.py` | ep15: the support desk (trusting tools, a secret code in the prompt), the canary, `leaks()`, the moderation check, `OutputGuard` |
| `redteam.py` | ep15: the OWASP 2026 table, the four attack goals, six jailbreaks, the attacker model, the scorer, `red_team()` and attack success rate |
| `secure_desk.py` | ep16: the locked-down tools (bound to the signed-in traveller, validated, limited), who gets which tool, the support and booking desks built from them, the built-in approval rule |
| `audit.py` | ep16: `scrub()` for secrets and PII, the hash-chained `AuditLog`, `AuditMiddleware` |
| `sandbox.py` | ep16: run model-written code in a subprocess with rlimits or a locked-down container, the seven probes, `ShellToolMiddleware` in a container |
| `mcp_trust.py` | ep16: pin each MCP tool's name, description and schema, compare on connect, the rug-pull server |
| `data/mcp_pins.json` | ep16: the pins for our own `mcp_server.py` |
| `risk.py` | ep16: `HaikuRiskClassifier`, a decision model for `AutoModeMiddleware` on our own model, and our instructions for it |
| `deep_agent.py` | ep17: the group-trip job, its reference answer, the grader, the deep agent (to-dos, a booking sub-agent, the file system) and ep07's orchestrator on the same job |
| `gateway.py` | ep18: timeout, retry + jitter, `TokenBucket`, `CircuitBreaker`, the `Gateway` fallback chain, `FakeProvider` / `Faulty` for fault injection, `OpenAIProvider` for any OpenAI-compatible endpoint |
| `faults.py` | ep18: the fault-injection scenarios and the jitter table |
| `fallback_graph.py` | ep18: the chain as a LangGraph graph (per-node timeout, `RetryPolicy`, `error_handler`), the middleware agent, a request counter |
| `caching.py` | ep19: `ExactCache`, `SemanticCache` + `facts()`, the semantic test pairs, the policy prefix and `measured_call()` for prompt caching, the KV-cache sums |
| `data/kv_models.json` | ep19: layer and head counts from four Qwen2.5 `config.json` files |
| `own_model.py` | ep20: our vLLM server as model A of the gateway, and the tables read from the Kaggle results |
| `kaggle/spike/` | ep20: the spike kernel (which vLLM, which attention backend, runs on a T4) |
| `kaggle/bench_src.py` | ep20: the benchmark that runs inside the Kaggle kernel (server, load, metrics, speculative decoding, gateway) |
| `scripts/make_kaggle_bench.py` | ep20: builds the one-file kernel `kaggle/bench/bench.py` (with `gateway.py` inside) |
| `app.py` | ep21: the FastAPI app: `/book`, `/ask`, `/ingest`, `/health`; `YATRA_MODE=naive` or `protected` |
| `bulkhead.py` | ep21: `Bulkhead` (a pool + a bounded queue + a wait limit), `Overloaded`, the mock model, retriever and embedder |
| `loadtest.py` | ep21: the open-loop load generator (a tiny HTTP client, one connection per request), the three scenarios, the table |
| `drain.py` | ep21: SIGTERM → `RunControl.request_drain()` → `GraphDrained` → resume |
| `service.py` | ep22: the deployed API: ep21's app + `/bookings` on a `PostgresSaver`, drained on shutdown |
| `Dockerfile`, `.dockerignore`, `requirements-app.txt` | ep22: the image: two stages, non-root, no torch, only the files it needs (ep28 adds the capstone's files: 379 MB → 509 MB) |
| `desk_app.py` | ep28: the capstone: every layer on the `/desk/ask` path, `/desk/feedback`, `/desk/metrics`, `/desk/canary` |
| `static/` | ep28: the web page (`index.html`, `desk.css`, `desk.js`, Geist fonts), served by `desk_app.py` at `/` |
| `capstone.py` | ep28: the traffic (golden questions, paraphrases, PNRs, 1 in 20 injections), the load run, the one screen |
| `docs/deploy-cloud-run.md` | ep28: the Cloud Run deploy steps (not run) |
| `saga.py` | ep23: the booking saga as a graph (error handlers → compensate) and in the Functional API, the in-memory and Postgres ledgers, the crash |
| `observability.py` | ep24: `TraceRecorder` (LangChain callbacks → OpenTelemetry spans, cost per request), the exporters (memory, console, Langfuse over OTLP), `summary()` with p50/p95, feedback scores, `check_cloud()` |
| `data/answer_golden.json` | ep25: 20 policy questions with their sources, a reference answer and must-have facts (4 can't be answered from their sources) |
| `prompts.py` | ep25: the policy desk's prompt, in versions that never change (`STABLE` is the one production runs) |
| `llm_evals.py` | ep25: the desk's answer, the fact check, the rubric and pairwise judges, faithfulness, answer relevance, error analysis, calibration (ECE, abstain curve), judge-vs-person agreement and Cohen's kappa |
| `data/answer_labels.json` | ep25: a person's pass/fail for each saved answer, to check the judge against (empty until the owner fills it in) |
| `data/agent_cases.json`, `data/agent_synthetic.json` | ep26: six booking cases written by hand and ten synthetic ones (trips picked by code, messages by Haiku) |
| `agent_evals.py` | ep26: the reference answer, outcome / effects / trajectory / tool-call checks, the agent prompt versions, synthetic cases |
| `gate.py` | ep26: the regression gate's five checks and thresholds, and the verdict |
| `.github/workflows/eval-gate.yml` | ep26: CI: ruff + pytest on every pull request, and the gate on real models when a prompt, the agent or an eval set changed (the key is a repository secret) |
| `release.py` | ep27: `PromptRegistry` (versions + labels), the Langfuse push, the flag and sticky buckets, the online checks, the z-test and the watcher, the simulation and the live canary |
| `budget.py` | the daily spend guard |
| `fake_llm.py` | the scripted model for tests |

## License

MIT

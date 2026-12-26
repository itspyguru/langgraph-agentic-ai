# Milestone 1 results: Foundations, ep01–ep07 (26 Dec 2026)

Real runs against OpenRouter, `anthropic/claude-haiku-5.5`, cost computed from the token counts at $0.10 / M in and
$0.50 / M out (`llm.CostMeter`). For the clean runs it matched the change in the key's `usage_daily` to within a
tenth of a cent. YatraDesk's clock is frozen at 2 Feb 2027, 10:00 IST. Package versions are the ones pinned in
`requirements.txt` (langgraph 1.3.6, langchain 1.7.1, langchain-core 1.9.6, langgraph-checkpoint-postgres 3.3.0,
fastmcp 4.2.11, mcp 2.4.1, a2a-sdk 1.4.1). Postgres is `pgvector/pgvector:pg17` from `compose.yaml`.

**Each tag runs on its own.** Each tag was checked out into a clean worktree with a new Python 3.12 venv,
installed from that tag's `requirements.txt` only, and run with no API key. Every tag passed:

| Tag | Tests (scripted model, no key) | `ruff` (STANDARD rules) | `grep ';\s*\S'` |
|---|---|---|---|
| ep01 | 6 passed | clean | nothing |
| ep02 | 12 passed | clean | nothing |
| ep03 | 22 passed | clean | nothing |
| ep04 | 25 passed (3 use the real Postgres, skipped if it is down) | clean | nothing |
| ep05 | 30 passed | clean | nothing |
| ep06 | 32 passed | clean | nothing |
| ep07 | 37 passed | clean | nothing |

`ruff.toml` turns on `preview`. Without it ruff ignores E301/E302/E305 and only warns that it did.

Times below are the agent's own run time, except ep05, which is wall time for the whole `cli.py` process
(about 2–3 s of that is Python imports).

## ep01: an agent from scratch, then the same in LangGraph

`python cli.py ep01 T-xx --mode plain|graph`. In plain mode the loop and tool schemas are written by hand on the
OpenAI SDK. In graph mode it is a `StateGraph` with `model` → `ToolNode` → `model` and `tools_condition`.

| Trip | Mode | Tools called | Outcome | Time | Cost |
|---|---|---|---|---|---|
| T-01 BLR→DEL, morning | plain | traveller, search, policy ×2 | no morning fare allowed (flexi ₹8,790 > staff cap, saver sold out). Offered evening GW-128 saver ₹5,710 and asked first | 6.6 s | $0.00124 |
| T-02 DEL→BOM, evening | plain | traveller, search, policy ×3 | listed 2 flights and asked which. **Said business ₹15,650 "is also in policy" without checking it** (manager cap is ₹12,000) | 6.5 s | $0.00116 |
| T-03 director, business | plain | traveller, search, policy ×3, hold, pay, email | **booked** GW-119 business ₹16,580 | 8.8 s | $0.00208 |
| T-04 staff, business | plain | traveller, search, policy ×3 | **refused** (P-01 cap, P-02 business for directors) | 5.5 s | $0.00098 |
| T-05 MAA→GOI, cheapest | plain | traveller, search, policy, hold, pay, email | **booked** JG-185 saver ₹3,160 | 7.1 s | $0.00167 |
| T-06 HYD→CCU on 4 Feb | plain | traveller, search | no flights that day, offered other dates | 3.6 s | $0.00052 |
| T-01 | graph | traveller, search, policy ×2 | same as plain: nothing fits in the morning, asked | 9.1 s | $0.00141 |
| T-02 | graph | traveller, search, policy, hold, pay, email | **booked** SG-102 saver ₹4,890 | 8.4 s | $0.00179 |
| T-03 | graph | traveller, search, policy ×3 | listed 3 business fares, asked which | 6.6 s | $0.00108 |
| T-04 | graph | traveller, search, policy ×5 | **refused** | 10.8 s | $0.00196 |
| T-05 | graph | traveller, search, policy, hold, pay, email | **booked** JG-185 | 8.0 s | $0.00163 |
| T-06 | graph | traveller, **search ×3** | no flights. "I tried three times and got only `...` each time" | 6.1 s | $0.00095 |

Two things to show on camera: T-02's unchecked "in policy" claim, which leads into ep03's validation, and graph-mode
T-06. The repeated searches there are the ep03 empty-list bug, already visible in ep01 (see ep03). Whether the
agent books or asks first varies between runs. Both are reasonable, and ep05 turns "ask first" into a real approval.

## ep02: LangGraph core

`python cli.py ep02 T-xx`, `python cli.py draw --png` (picture: `docs/ep02-graph.png`, rendered by mermaid.ink).
There are nine nodes and two conditional routers, and only `parse` calls the model.

| Trip | Route taken | Outcome | Time | Cost |
|---|---|---|---|---|
| T-01 | parse → search (3) → pick → nothing_allowed | no allowed morning fare | 2.6 s | $0.00010 |
| T-02 | parse → search (3) → pick → hold → pay → email | booked SG-102 saver ₹4,890 | 2.0 s | $0.00010 |
| T-03 | … → pick → hold → pay → email | booked GW-119 business ₹16,580 | 1.1 s | $0.00010 |
| T-04 | … → pick → nothing_allowed | refused | 2.4 s | $0.00010 |
| T-05 | … → pick → hold → pay → email | booked JG-185 saver ₹3,160 | 1.7 s | $0.00010 |
| T-06 | parse → search (0) → no_flights | no flights | 1.3 s | $0.00010 |
| T-07 (added for P-03) | … → pick → ask_manager | JG-221 is 3 days away, manager must approve | 2.0 s | $0.00010 |

702 tokens in and 61 out per trip. Next to ep01's ReAct agent it is 3–5x faster and 5–20x cheaper, because the
route is ours and not the model's. That is the "why a graph" point for the episode.

## ep03: ReAct with `create_agent`, stop conditions, validated output

`python cli.py ep03 T-08 --limits none|hand|middleware --output hand|tool`. T-08 asks for "the cheapest Pune to Delhi
flight on any day from 3 to 12 Feb". There are no flights from 3 to 5 Feb.

| Run | Tools | Outcome | Model calls | Time | Cost |
|---|---|---|---|---|---|
| T-08, no limits, **before the fix** | traveller + **70 searches** | `GraphRecursionError` at the recursion limit, no answer | 15 | 31.6 s | $0.01992 |
| T-08, no limits, after the fix | traveller, 10 searches, 7 policy checks, hold, pay, email | **booked** GW-201 saver ₹6,000 (10 Feb), 1 ToolStrategy retry | 8 | 15.5 s | $0.00597 |
| T-08, our limits (`before_model` + `wrap_tool_call`) | 10 parallel searches: 3 ran, **7 blocked** | `no_flights`, "6 to 12 Feb were never checked" | 2 | 5.3 s | $0.00115 |
| T-08, `ModelCallLimitMiddleware` + `ToolCallLimitMiddleware` | same, 3 ran, 7 blocked | `no_flights`, 1 ToolStrategy retry | 3 | 7.0 s | $0.00165 |
| T-02, `--output hand` (JSON + repair loop) | traveller, search, policy, hold, pay, email | `booked` SG-102 ₹4,890, 0 repairs | 7 | 10.6 s | $0.00213 |
| T-05, `--output hand` | same | `booked` JG-185 ₹3,160, 0 repairs | 7 | 10.7 s | $0.00201 |
| T-02, `--output tool` (`ToolStrategy`) | traveller, search, policy ×4, email | `needs_choice` (two evening fares), **1 retry: `message` over 300 characters** | 6 | 9.2 s | $0.00227 |
| T-05, `--output tool` | traveller, search, policy, hold, pay, email | `booked` JG-185 ₹3,160 | 6 | 7.6 s | $0.00201 |

**Two real bugs, both kept in the code as comments and tests:**

1. **The empty list.** `search_flights` used to return a bare list. LangGraph's `ToolNode` (`msg_content_output`)
   treats a list as content blocks, and `all([])` is `True`, so an empty result became an empty `ToolMessage`.
   OpenRouter passed it on to Claude as `"..."`, so the model searched again, 70 times, until
   `GraphRecursionError`. Returning a dict (`{"date", "count", "flights"}`) fixed it.
   `test_empty_search_reaches_the_model_as_text` pins it down.
2. **`recursion_limit` counts middleware.** Every middleware hook is its own graph node, so with two limit
   middlewares one model→tools loop is 5 steps, not 2. With `recursion_limit=30`, LangGraph stopped the run at 6
   model calls, before `ModelCallLimitMiddleware(run_limit=6)` could. Now `recursion_limit=100` and
   `MAX_MODEL_CALLS=10` (a booking with a structured answer takes 7 calls). The CLI says which limit stopped a run.

Validation: `BookingResult` checks the model's numbers against the real data. A `price` must equal the seed fare,
and a `booked` status needs a `payment_id` we really made. No run in this set produced a wrong price, but ep01's T-02
shows the model will claim things it never checked. The by-hand repair loop is covered by tests (a made-up price
is fixed on the next try). ToolStrategy's real retries were all the 300-character `message` cap.

## ep04: memory

`docker compose up -d postgres`, `python cli.py ep04 demo`, `python cli.py ep04 long --compaction hand|middleware`.

Demo (`--compaction hand`, traveller TR-02):

| Thread | Turn | What it shows | Messages in thread | Calls | Time | Cost |
|---|---|---|---|---|---|---|
| A | "remember: aisle seat, never Garuda Wings" | `remember_preference` ×2 into `PostgresStore` | 5 | 2 | 2.6 s | $0.00039 |
| A | "Delhi to Mumbai on 10 Feb, evening" | one flight, JG-105 (Jugnu Air) | 9 | 2 | 3.2 s | $0.00058 |
| A | "book the cheapest one that fits what I told you" | **compacted 9 old messages**, booked JG-105 saver ₹4,830, said seat selection isn't supported | 13 | 7 | 11.3 s | $0.00227 |
| B (new thread) | "which airline do I avoid, what seat?" | answered from the store: Garuda Wings, aisle | 2 | 1 | 1.3 s | $0.00020 |
| B | "which flight did you book a minute ago?" | "I haven't booked a flight for you" (threads are separate) | 4 | 1 | 1.7 s | $0.00023 |

The demo total was 13 calls and $0.00367. Thread B had 8 checkpoints in Postgres after its two turns.

Long chat, 6 turns (fare questions on 4 routes, then "which day was cheapest for Delhi–Mumbai?"):

| Compaction | Messages after each turn | Final answer | Calls | Cost |
|---|---|---|---|---|
| by hand (`before_model` + `RemoveMessage(REMOVE_ALL_MESSAGES)`) | 5, 9, 13, **9**, 13, 15 | correct: 10 Feb, JG-105 ₹4,830, ₹60 less than 9 Feb | 12 | $0.00467 |
| `SummarizationMiddleware(trigger=("messages", 14), keep=("messages", 6))` | 4, 8, 12, **8**, 12, 14 | correct, the same | 12 | $0.00487 |

`recent_start()` never cuts a tool call off from its result: it moves the cut back to a user message.

## ep05: streaming + human in the loop

`python cli.py ep05 book T-xx --decision approve|reject|edit:<class>|ask [--pause] [--naive]`,
`python cli.py ep05 resume <thread>`, `python cli.py ep05 agent T-05`. Streaming uses
`stream_mode=["updates", "custom", "messages"]`, `version="v2"`. The CLI prints progress from `get_stream_writer()`
and the confirmation token by token.

| Run | Holds in Postgres | Outcome | Calls | Wall time | Cost |
|---|---|---|---|---|---|
| T-05 approve | **1** (the re-run printed `repeated=True`) | paid, emailed, streamed confirmation | 2 | 6.6 s | $0.00040 |
| T-05 approve, `--naive` (no idempotency key) | **2** (H-71 and H-72 for one booking) | paid H-72, H-71 left held | 2 | 6.8 s | $0.00043 |
| T-03 reject | 1, released | "Booking rejected … nothing was charged" | 1 | 4.0 s | $0.00015 |
| T-02 `--pause`, then `resume --decision edit:flexi` **in a new process** | 2: saver H-20 released, flexi H-21 held | edit → policy check → asked again → approve → paid ₹7,090 | 1 + 1 | – | $0.00015 + $0.00026 |
| `HumanInTheLoopMiddleware(interrupt_on={"pay_for_hold": True})`, T-05 | in memory | paused before `pay_for_hold({'hold_id': 'H-001'})`, approved, booked | 6 | 10.5 s | $0.00166 |

The idempotency key is `"<thread>:hold:<flight>:<class>"`, so an edit to another class makes a new hold (and
releases the old one), while a re-run of the same class returns the first hold. Payment and email have keys too.

**Real issue: streaming hid the parse cost.** `with_structured_output()` on `ChatOpenAI` defaults to
`method="json_schema"`. When the graph streams, that call came back without token usage, so the first ep05 runs
reported $0.00000 for `parse`. `stream_usage=True` alone did not fix it. `method="function_calling"` reports usage
streamed and not streamed (811 in / 111 out), so `trip_graph.parser` uses it from ep05 on. Runs at the ep02 tag
still use json_schema and are not streamed, so their numbers above are right.

## ep06: MCP

`python mcp_server.py --http` (FastMCP 4.2.11 on `127.0.0.1:8811/mcp`), `python cli.py ep06 inspect`,
`python cli.py ep06 agent T-xx [--transport http|stdio|memory] [--time]`.

`inspect`, over both HTTP and stdio, lists `search_flights` and `flight_details`. `call_tool(search_flights)`
returns 3 flights and `read_resource(yatradesk://policies)` returns 961 characters.

| Run | Tools the agent saw | Outcome | Calls | Time | Cost |
|---|---|---|---|---|---|
| T-05 over HTTP | 2 MCP + 5 local | booked JG-185 ₹3,160 | 6 | 9.5 s | $0.00174 |
| T-05 over stdio (`MCPAdapter(Path("mcp_server.py"))`) | same | booked JG-185 | 6 | 11.1 s | $0.00176 |
| T-09 + `mcp-server-time==2026.12.25` (uvx, stdio) | + `get_current_time`, `convert_time`, `get_time_ago` | booked GW-121 business ₹17,920. `convert_time`: lands 08:25 IST = **02:55 London** | 6 | 11.5 s | $0.00261 |

The time server works off the real date, not YatraDesk's frozen clock. That's fine here (GMT in both December
and February), but don't ask it what "today" is on camera.

## ep07: multi-agent

`python cli.py ep07 orchestrate T-10 [--policy a2a]`, `python a2a_policy.py` (A2A on `127.0.0.1:8812`),
`python cli.py ep07 handoff T-05`. T-10 asks for two trips and a lounge-access question.

| Run | Top-level tool calls | Outcome | Calls (all agents) | Time | Cost |
|---|---|---|---|---|---|
| orchestrator, local policy agent | `book_trip` ×2 (parallel), `ask_policy_desk` | both booked (JG-185 ₹3,160, SG-102 ₹4,890), "no lounge, P-05" | 16 | 12.6 s | $0.00425 |
| orchestrator, policy desk **over A2A** | same | the same, and the policy answer came from the A2A service | 14 (+1 on the server) | 20.9 s | $0.00458 + $0.00028 |
| handoff, T-05 (**before the fix**) | `transfer_to_booking_desk` → booking desk | booked, but told the traveller "I also made an initial call to a `transfer_to_booking_desk` tool that isn't among my available tools" | 7 | 15.1 s | $0.00206 |
| handoff, T-05 (after) | handoff, then the booking desk's six tools | booked JG-185, clean reply | 7 | 9.2 s | $0.00180 |
| handoff, "can a manager fly business DEL→BOM?" | `read_policies` | the front desk answered itself (no, P-02), no handoff | 2 | 3.2 s | $0.00026 |
| A2A alone: "can staff expense lounge access?" | – | "No … P-05" | 1 | 2.7 s | $0.00019 |

The subagents run in their own context. Only their final reports come back into the orchestrator's history (the
test checks it has 6 messages for two jobs), and the meter
still counts the specialists' calls, because the callbacks follow the call into the tool.

**Two real issues, both fixed:**
1. **The handoff passed too much.** The front desk first handed over its whole state, including its own
   `transfer_to_booking_desk` call and `ToolMessage`. The booking desk read that call as its own and mentioned it
   to the traveller. Now `visible_chat()` passes only what the traveller saw.
2. **The agent card's URL routes the messages.** An offline test server on port 8819 still served a card that
   said 8812. The client fetched the card from 8819, then sent the message to the real server on 8812. That was
   one unplanned real call, about $0.0002. Now `make_card(url)` is built from the address the server really runs on.

## API checks against the installed packages (research §3)

**Confirmed:** every version in §3, and:
- `create_agent(model, tools, *, system_prompt, middleware, response_format, state_schema, context_schema,
  checkpointer, store, name, …)`
- the middleware names (`ModelCallLimitMiddleware(thread_limit, run_limit, exit_behavior)`,
  `ToolCallLimitMiddleware(tool_name, …)`, `SummarizationMiddleware(model, trigger, keep)`,
  `HumanInTheLoopMiddleware(interrupt_on, interrupt_mode="batched"|"per_call")`, plus `AutoMode`, `PII`, `ModelRouter`,
  `ToolSearch`, `ModelFallback`, `ModelRetry`)
- `ToolStrategy` / `ProviderStrategy`
- `interrupt()` + `Command(resume=)`, and the node re-runs from the top on resume (seen for real)
- `invoke(version="v2")` → `GraphOutput(value, interrupts)`, and `stream(version="v2")` chunks `{type, ns, data}`
- `get_stream_writer()`, `PostgresSaver` / `PostgresStore` + `setup()`
- `langchain.mcp.MCPAdapter` (beta, built on FastMCP, `list_tools()`)
- a2a-sdk 1.4.1: A2A spec 1.0, JSON-RPC / REST / gRPC, v0.3 compat through `enable_v0_3_compat`, card at
  `/.well-known/agent-card.json`

**Different from the research, or worth knowing:**
- **`MCPAdapter` rejects a string script path.** §3 says "a script path means stdio". A `str` target must be an
  http(s) URL, and a local server needs a `pathlib.Path`, a FastMCP transport, an `MCPConfig`, or the in-process
  `FastMCP` object.
- **`mcp` 2.x renamed its built-in FastMCP** to `MCPServer` (`from mcp.server.mcpserver import MCPServer`), and
  `mcp.server.fastmcp` no longer imports. We use the standalone `fastmcp` package.
- **`ToolNode(handle_tool_errors=)` still exists** in langgraph-prebuilt 1.2.0. It is stale only in the sense that
  `create_agent` takes a list of tools.
- The ToolNode empty-list behaviour, `recursion_limit` counting middleware nodes, and the json_schema streaming usage
  gap are all above. None of them are in §3.
- `ChatOpenAI.stream_usage` defaults to `None`, so `llm.make_model()` sets it to `True`.
- `HumanInTheLoopMiddleware` resumes with `{"decisions": [{"type": "approve"}]}`. An edit is
  `{"type": "edit", "edited_action": {...}}` and a reject is `{"type": "reject", "message": ...}`.
- `ToolRuntime` has `state, context, config, stream_writer, tool_call_id, store, tools, execution_info,
  server_info`. Annotate it as `ToolRuntime[TravelContext]`, or Pydantic warns while serializing `context`.
- a2a-sdk 1.x types are protobuf messages: `AgentCard(supported_interfaces=[AgentInterface(url, protocol_binding=
  "JSONRPC", protocol_version="1.0")])`, `Role.ROLE_AGENT`. `create_client()` is async, and the server warns that
  "Legacy A2A tracing is deprecated".
- `draw_ascii()` needs `grandalf` (not installed), and `draw_mermaid_png()` calls the mermaid.ink web service.
- Subagents: `create_agent(name=...)` sets the `lc_agent_name` that `langchain/agents/_subagent_transformer.py` uses
  to show nested agents as `run.subagents`.
- **Not checked** (not needed in M1): the `create_supervisor` deprecation (langgraph-supervisor is not installed),
  the `stream_events(version="v3")` deprecation, `PIIMiddleware` redacting output, `AutoModeMiddleware`.

## Spend

The key's `usage_daily` went from $0.0147 at the start of this job to $0.142 after the last run: **$0.127**. Other
jobs share the key, so that is an upper bound. The meters above add up to about $0.115. The biggest single item was
ep03's runaway before the fix, which ran twice, about $0.035 together. The guard (`budget.py`, which stops at $2.50)
ran before every batch and never came close.

## Things to know for filming

- `ep01` keeps the empty-list bug on purpose: graph-mode T-06 searches three times. ep03 is where it is found and
  fixed. Say so in ep01, or accept that the graph mode may wander on a no-flight day.
- Model outputs vary (whether it asks or books, how many policy checks). The outcomes above held on every rerun of
  the same trip: refuse T-04, book T-05 as JG-185, no flights for T-06, ask_manager for T-07.
- ep04/ep05 need `docker compose up -d postgres`. The tests that need Postgres skip themselves when it is down.
- ep06 `--time` needs `uvx` (it fetches mcp-server-time 2026.12.25 the first time). ep07 `--policy a2a` needs
  `python a2a_policy.py` running.
- Holds and payments from ep05 pile up in Postgres across runs (H-70 and so on). `docker compose down -v` wipes
  them.

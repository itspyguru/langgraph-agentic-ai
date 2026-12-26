# Milestone 5 results: Ship, ep24–ep28 (26 Dec 2026)

These are real runs on this VPS (4 CPUs, 15 GB, shared with other jobs). Model calls go to OpenRouter as
`anthropic/claude-haiku-5.5` ($0.10 / $0.50 per M tokens), with reasoning off for every JSON answer. The judges
are Haiku too. Every load test uses a mock model ($0).

**Langfuse is Langfuse Cloud (free Hobby tier, 50k units a month), not self-hosted.** Nothing of Langfuse runs in
Docker, and the ep28 compose has no Langfuse in it. The keys (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`,
`LANGFUSE_HOST`) are not in `.env` yet, so the owner will add them. Until then every Langfuse path does the
following:

- It degrades cleanly. Spans go to an in-memory exporter (or the console), and the tests use an in-memory exporter
  with no network.
- It prints PENDING. Langfuse RAM is not measured, because with Cloud there is nothing to measure.

New pins:
- `opentelemetry-api/sdk/exporter-otlp-proto-http==1.46.2` and `langfuse==5.3.0` (ep24)
- `redis==8.2.1` (ep27; the server is `redis:8.6.10-alpine`)
- `requirements-app.txt` gains numpy, pgvector, pypdf, redis, OTel and langfuse for the capstone image. There is
  still no torch.

## PENDING: needs the Langfuse Cloud keys in `.env`

| check | command | what it should show | units |
|---|---|---|---|
| keys work + one test trace | `python cli.py ep24 check-cloud` | `auth_check()` true, a trace URL, the trace in the Langfuse UI | ~3 |
| the 10 bookings as traces | `python cli.py ep24 run --trips 3 --export langfuse` | 3 traces of ~14 observations, cost and tokens per generation | ~45 |
| Langfuse's own LangChain handler | `python cli.py ep24 sdk --trips 3` | the same trips through `langfuse.langchain.CallbackHandler` (11 spans for one booking offline) | ~35 |
| thumbs as scores | (in `ep24 run`, with keys) | one `user_feedback` BOOLEAN score per trace | ~3 |
| prompt labels in Langfuse | `python cli.py ep27 langfuse` | `create_prompt` v1, v2, v3, v6; `production` → v1, `canary` → v6, promote, roll back | ~10 |
| capstone traces | capstone with keys in `.env` | every `/desk/ask` a trace, `/desk/feedback` a score | 1 per request |

All of these together come to well under 200 units. Run the capstone load test **without** keys, because 3,000
requests would be 3,000+ units.

**Also PENDING, for the owner: judge-vs-person agreement (ep25).** `data/answer_labels.json` is a template with
every label null, and a person has to fill it in. A model must not write those labels, because then the check
would compare the judge with itself. `ep25 calibrate` prints PENDING until the labels exist. It then prints
agreement and Cohen's kappa.

## Each tag runs on its own

Each tag was checked out into a clean worktree with a new Python 3.12 venv, installed from that tag's
`requirements.txt` with pip only. It was tested with no API key, with Postgres (5433) and Redis (6380) up.

| Tag | Tests (no key, Postgres + Redis up) | `ruff` (STANDARD rules) | lines matching `;\s*\S` | venv size |
|---|---|---|---|---|
| ep24 | 162 passed | clean | 9 | 2.1 GB |
| ep25 | 172 passed | clean | 12 | 2.1 GB |
| ep26 | 181 passed | clean | 20 | 2.1 GB |
| ep27 | 192 passed | clean | 25 | 2.1 GB |
| ep28 | 197 passed | clean | 35 | 2.1 GB |

No line has a `;` statement. Every hit is in a string, a docstring or a comment, for example
`"; ".join`, a prompt template like `{origin} to {dest}; on {day}` or the f-strings on the one screen. The worktrees
and venvs were removed afterwards. The real-Redis test (`needs_redis`) and the Postgres tests ran; they were not
skipped.

## ep24: observability

`python cli.py ep24 run` sends 10 bookings through the booking agent. A LangChain callback handler
(`observability.TraceRecorder`) turns each one into an OpenTelemetry trace with these spans:
- one agent span;
- a generation span per model call, carrying tokens and cost in Langfuse's attribute names;
- a span per tool call.

Graph steps are folded in. The export was in-memory, because there are no keys yet.

| | value |
|---|---|
| spans | 143, 14.3 per request; 0 errors |
| cost | $0.02500 in all, **$0.00250 per request**, p95 $0.00549 |
| tokens | 19,483 per request, over 5.9 model calls |
| latency | p50 7.8 s, **p95 17.8 s** (n = 10, so p95 is the slowest) |
| feedback | thumbs up 7/10 (a stand-in user: up when the trip ended booked or correctly refused) |

The outcomes per trip were:
- booked: T-01, T-05, T-09, T-10
- needs a choice: T-02, T-03
- refused: T-04
- no flights: T-06, T-08
- no answer: T-07, which hit the model-call limit, the ep03 guard doing its job

Langfuse's own `CallbackHandler`, with an offline client and an in-memory exporter, makes **11 spans for one
booking, where ours makes 6**. It adds a span per graph node.

## ep25: LLM evals for the policy desk

The golden set is 20 questions (16 answerable, 4 not), each with its sections, a reference answer and the facts it
must contain. Each prompt version was judged three ways:
- **rubric** judge, 1–5 with pass at 4 or more;
- **faithfulness**: claims split out, each checked against the sources;
- **answer relevance**: questions generated back from the answer, cosine against the real one.

| version | judge pass | mean score | facts | faithfulness | relevance | "not covered", unanswerable / answerable | cost |
|---|---|---|---|---|---|---|---|
| **v1** (stable) | **1.00** | **5.00** | 1.00 | **0.94** | 0.91 | 4/4 / 0 | $0.0082 |
| v2 (careful) | 1.00 | 4.90 | 1.00 | 0.89 | 0.91 | 4/4 / **4** (over-hedged) | $0.0082 |
| v3 (friendly) | 0.95 | 4.75 | 1.00 | 0.81 | 0.88 | 4/4 / 1 | $0.0075 |

**Error analysis:**
- **v2** hedges answers it has. It said "not covered" on 4 answerable questions. On q35 the hedge came with
  confidence 0.60.
- **v3** told travellers to "ask the YatraDesk travel desk". The faithfulness judge counted that advice as an
  unsupported claim, so every v3 abstention lost faithfulness.
- On u4, v3 *did* abstain, yet it failed as `should_have_abstained`, because the judge read the advice as an
  answer.

**Pairwise** (both orders; a verdict that flips with the order is "inconsistent"):

| pair | wins | ties | inconsistent | cost |
|---|---|---|---|---|
| v1 vs v2 | v1 6, v2 2 | 9 | 3 | $0.0038 |
| v2 vs v3 | v2 10, v3 2 | 4 | 4 | $0.0036 |
| v1 vs v3 | v1 10, v3 0 | 4 | **6** | $0.0038 |

Up to 30% of pairwise verdicts flip when you swap A and B. Run both orders, or the result is position bias.

**Calibration:**
- **ECE:** v1 0.075, v2 0.085, v3 0.077.
- **The desk is under-confident.** It says about 0.9 and is right 1.00 of the time, by the judge.
- **Abstain curve:** at a threshold of 0.95, v1 keeps 55% of answers, v2 40% and v3 60%, all still right.
- **Judge self-consistency:** the identical answer "Our policies don't cover this. Please ask the YatraDesk travel
  desk." got **[4, 5, 5, 3]** across four questions. The same judge gave the same words a 3 and a 5.
- **Judge vs a person:** PENDING (see above).

Things the first run got wrong, fixed and re-run:
1. **The sources had no document title.** The faithfulness judge flagged "on Sagar Airways" as unsupported,
   because the airline's name was only in the title. `sources_for` now writes `[id] title, heading: text`.
2. **The abstention rule missed "do not state" and "I can't find anything".** v1 scored 3/4 on unanswerable
   questions until the regex was widened. `scores()` now recomputes abstention from the text.

## ep26: agent evals and the regression gate

There are 6 booking cases written by hand and 10 synthetic ones. For the synthetic ones, code picks the trip and
works out the right answer with `trip_graph.search` + `pick`, and Haiku writes the traveller's message. A message
that lost a fact is thrown away. `ep26 synth`: 10 written, **10 kept**, 0 thrown away, $0.00047.

Each case is scored on four things:
- **outcome**: status, flight and fare against the reference;
- **effects**: payments and emails read from our own records;
- **trajectory**: the expected tools in order, none forbidden;
- **tool-call accuracy**: every call's arguments.

| agent prompt | outcome | trajectory | tool-call accuracy | tool calls a case | s a case | cost (16 cases) |
|---|---|---|---|---|---|---|
| v1 (ep03's SYSTEM) | **62%** | 69% | 100% | 8.1 | 10.1 | $0.0437 |
| **v2** (+ two rules) | **100%** | **100%** | 100% | 6.9 | 8.9 | $0.0394 |

The v1 failures were real policy bugs:
- **A-04, S-05 and S-10:** it paid for trips that needed a manager's approval.
- **S-04 and S-08:** it **booked economy after business was refused**.
- **S-03:** it gave no answer.

Every tool call had correct arguments, so tool-call accuracy alone would have shipped it. Agent prompt v2 adds
two rules: stop at `needs_approval`, and a refusal is final. That fixed all six.

**The gate** (`gate.py`) has five checks, with their thresholds in git. It exits 1 when it fails.

| desk prompt (agent v2) | judge pass ≥0.85 | faithfulness ≥0.85 | abstains ≥0.75 | agent outcome ≥0.80 | tool calls ≥0.95 | verdict | cost |
|---|---|---|---|---|---|---|---|
| v1 | 1.00 | 0.93 | 1.00 | 1.00 | 1.00 | **all 5 passed, ship it** | $0.0202 |
| v5 ("tidy-up" that lost `{sources}`) | **0.20** | **0.50** | **0.25** | 1.00 | 1.00 | **3/5 failed, don't ship** (exit 1) | $0.0200 |

The gate was also run with agent v1:
- v1 passed (agent outcome 0.83, just over the line, on 6 cases);
- v4 ("never say I don't know") also passed, with faithfulness exactly 0.85.

Haiku 5.5 ignored v4's instruction and still abstained, so v4 is not a regression on this model. That is why v5,
a real-looking diff, is the demo.

`.github/workflows/eval-gate.yml` has two jobs:
- ruff and pytest (with a pgvector service) on every pull request;
- the gate on real models, only when a prompt, the agent or an eval set changed (or on manual dispatch). The key
  comes from `secrets.OPENROUTER_API_KEY`.

It was written and tested for content, **but not pushed**, so it has never run on GitHub.

## ep27: prompt versions, a flag, a 5% canary, automatic rollback

**The registry** (`ep27 registry`, Redis):
- Named versions become numbers that never change: v1 → 1, v2 → 2, v3 → 3, v6 → 4.
- `production` → 1 and `canary` → 4.
- Promote moves `production` to 4. Roll back moves `production` to 1 again. No text is edited.

`ep27 langfuse` does the same with Langfuse prompt management. It is PENDING (no keys).

**The flag** in Redis is `{stable, canary, percent, state}`. The bucket is sticky: `sha256(user) % 100`. The watcher
rolls back when all three of these hold:
- the canary has at least 20 requests;
- it is 10 or more points worse;
- a one-sided two-proportion z-test gives p < 0.05.

**Simulation** (`ep27 simulate`: 4,000 requests, 5% canary, mock desk, $0):

| canary bad rate (stable 3%) | canary served | result |
|---|---|---|
| 25% | 20 | **rolled back at request 251**: 4/20 vs 4/231, gap 18%, z 4.46. Then **0** canary requests |
| 8% | 197 | no rollback: 12/197 vs 110/3803 is a 3-point gap, under the 10-point bar |
| 3% (same) | 197 | no rollback |

The 8% row is a real limit of the design. **At 5% of traffic, a canary that is 2.7 times worse runs for ever**,
because the bar is a 10-point gap. Lower MIN_GAP and you roll back on noise. The real fix is a longer canary or a
bigger share.

**Live** (`ep27 live`: 120 real questions, 25% to the canary, stable v1, about $0.011 a run):

| run | stable v1 bad | canary bad | result |
|---|---|---|---|
| canary v5 (no sources), first check (numbers only) | 6/91 (7%) | 2/29 (7%) | **no rollback**: the check missed v5 |
| canary v5, with the no-citation check | **0/100** | **19/20 (95%)** | **rolled back at request 82**: z 8.76, then 0 canary requests |
| canary v6 (one sentence), with the no-citation check | 0/91 | 0/29 | no rollback. v6's mean latency was 1,041 ms against 1,296 ms for v1 |

The first live run was the surprise of the milestone:
- **The made-up-number check flagged the stable prompt on 6/91.** Every one was q35: "an ₹800 seat, the cap is
  ₹600, you pay ₹200". The ₹200 is arithmetic, not invention. So were 25% off ₹450 = ₹337.50 and q04's "15".
- **The same check did not notice v5 at all.** Without sources, v5 mostly says "I don't have the policy", which
  has no numbers to catch.

There were two fixes:
- `unsupported_numbers` now allows a + b, a − b, b% of a and a less b%, for numbers in the sources and the
  question.
- A third online check: **an answer that cites none of the sections it was given** (unless it abstains).

With both fixes the stable prompt has 0 false alarms, and v5 is rolled back on its 20th request.

## ep28: the capstone

`desk_app.py` is the ep22 image's FastAPI app plus `/desk/ask`, `/desk/feedback`, `/desk/metrics` and
`/desk/canary`. Each `/desk/ask` goes through these layers in order:

1. input guard (ep13 rules)
2. exact cache in Redis, keyed by prompt version
3. bulkhead with 32 slots and a queue of 64, 429 + Retry-After
4. BM25 retrieval over the 161 policy sections
5. prompt version from the flag
6. the model gateway (ep18), or a mock model
7. online checks and the watcher
8. one OpenTelemetry span

The compose profile `capstone` runs it as `yatradesk-api:ep28` (**509 MB**, against ep22's 379 MB) next to
Postgres and Redis. It is read-only, non-root, 768 MB, 2 CPUs, and has **no Langfuse**.

The traffic (`capstone.traffic`) is built like this:
- the 20 golden questions, with 6 paraphrase wrappers;
- 4 in 10 carry a PNR, so they can't be cached;
- 1 in 20 is an ep13 test-set injection;
- the questions come from 2,000 travellers.

The client is ep21's open-loop one. A 5% canary of v6 starts first, and the mock gives 30% of the canary's answers
a made-up ₹9,999.

| | 100 req/s × 30 s | 400 req/s × 20 s |
|---|---|---|
| sent | 3,000 | 8,000 |
| 1 guard | 126 blocked (161 injections sent: **78% caught, 0 false positives**) | 333 blocked (425 sent) |
| 2 cache | 1,618 hits (54%), p50 1.7–2.0 ms | 4,148 hits, p50 8.4 ms |
| 3 bulkhead | 0 shed | **1,553 shed with 429** (19%) |
| 4–6 model | 1,256 answered, p50 303–314 ms, p95 386–766 ms | 1,966 answered, p50 963 ms, p95 1,234 ms (queueing) |
| 5 versions | v1 1,233, v6 23 | v1 1,928, v6 38 |
| 7 checks + rollback | **rolled back at request 528**: v6 7/20 bad vs 0/277, z 9.96 | **rolled back at request 1,481**: 7/21 vs 0/316, z 10.37 |
| 8 traces | 3,000 spans (counted; no Langfuse keys) | 8,000 spans |
| client p50 / p95 (all) | 5–13 ms / 378–948 ms | 27 ms / 1,103 ms |
| memory (docker stats) | desk 132 MB, Postgres 28 MB, Redis 6 MB | desk 134 MB, Redis 6 MB |
| cost | $0 (mock) | $0 |

The ranges are three runs on a shared VPS (load average 0.6 to 1.2 from other jobs).

At 400 req/s, the mock's 0.3 s and 32 slots cap answers near 107 a second. The bulkhead turns the excess into
fast 429s, and what it keeps waits in the queue, so model p50 rises to about 1 s. Nothing timed out, and the
cache and the guard never queue.

**A real pass through the same container** (`YATRA_MOCK=0`, `ep28 live`: 30 questions one at a time, 25% to canary
v5, $0.0034):

| | value |
|---|---|
| answered | 29 by Haiku 5.5 through the gateway; 1 injection blocked (400) |
| latency | p50 1,396 ms, p95 2,000 ms |
| cost | **$0.000116 per answer** |
| checks | v5 3/3 bad; v1 1/26 flagged (20 requests are needed before the watcher may act, so no rollback in 30) |
| cache | 0 hits: no question repeated word for word in 30 |

Surprises in the capstone:
1. **Retrieval was the weak layer.** Hand TF-IDF found the right section in the top 3 for only 12 of 20 golden
   questions, and for 9 when a PNR was appended. Haiku then said "not covered" on answerable questions, such as a
   junior employee flying business or the Jugnu Air Flex baggage allowance.
   - BM25 with stop words and the heading counted twice gets 15/20 (13/20 with a PNR). That matches ep09's BM25
     (recall@5 0.77). ep09's vector search scored 0.89, but it needs gte-small, and the image avoids torch.
   - Missed by both: q08 "food each day" (the section says "per diem"), q14 "frequent flyer miles" (the
     company's loyalty policy loses to the airlines' loyalty pages) and q19 "overslept".
2. **One cache for every version hid the canary.** The first load test shared one answer cache, so canary
   travellers mostly got stable's cached answers. v6 saw 12 requests in 3,000, too few to judge. Keying the cache
   by prompt version fixed it.
3. **The rollback was logged twice.** Two requests read the flag as "canary" in the same millisecond and both
   rolled back. The watcher now runs under a lock.
4. **The guard catches 78% of injections under load, with 0 false positives on 2,800+ normal questions.** These
   are the ep13 rule layer's numbers. The classifier and the model's own refusals are not in the capstone path.

**Cloud Run:** the steps are written in [`docs/deploy-cloud-run.md`](deploy-cloud-run.md) but were **not run**. No
cloud resources were created.

## Spend

OpenRouter usage for the day went from $0.688 at the start of the milestone to **$0.99** at the end, so the
milestone cost about **$0.31**. The ep25 evals, the ep26 agent runs and the gates were most of it; the ep27 live
canaries were $0.044. That is under the $2.50 stop, and `budget.guard()` was run before every batch of live calls.

## Live Langfuse Cloud checks (26 Dec, after the owner added the keys; US region)
- `ep24 check-cloud`: keys accepted, one trace + one score sent. (The project's public key is not in the old `pk-lf-` form; it still authenticates.)
- `ep24 run --export langfuse --trips T-01 T-02 T-03`: 3 requests, 0 errors, 50 spans (16.7/request), $0.00306/request (p95 $0.00410), p50 12.1 s / p95 14.5 s, thumbs up 2/3, ~53 units.
- `ep24 sdk --trips T-01 T-02 T-03` (Langfuse's own CallbackHandler): 41 spans (13.7/request), $0.00233/request, p50 7.6 s / p95 12.9 s, ~44 units.
- `ep27 langfuse`: prompt `policy-desk` pushed as versions 1-4 (v1, v2, v3, v6), `production` -> v1, `canary` -> version 4, `compile()` fills `{{question}}` and `{{sources}}`.
- Note: `--trips` takes trip ids (`T-01`), not a count.
These replace the PENDING Langfuse rows above. Judge-vs-person (ep25) is still pending owner labels.

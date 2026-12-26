# Milestone 2 results: Knowledge, ep08–ep12 (26 Dec 2026)

Real runs on this VPS (4 CPUs, shared with other jobs). Model calls go to OpenRouter, `anthropic/claude-haiku-5.5`,
priced at $0.10 / M in and $0.50 / M out as in M1. Embeddings, re-rankers and ColBERT run locally on the CPU.
Postgres is `pgvector/pgvector:1.0.0-pg17` (the same image M1 used, now pinned; pgvector 1.0.0). New pins:
torch 2.11.0 (CPU wheel on Linux), sentence-transformers 5.3.0, transformers 5.3.0, numpy 2.5.5, pgvector 0.5.1,
pypdf 7.4.2, fpdf2 2.9.0 (ep08) and pylate 1.6.0 (ep12).

**Each tag runs on its own.** Each tag was checked out into a clean worktree with a new Python 3.12 venv,
installed from that tag's `requirements.txt` with pip only, and tested with no API key:

| Tag | Tests (no key) | `ruff` (STANDARD rules) | `grep ';\s*\S'` | venv size |
|---|---|---|---|---|
| ep08 | 46 passed | clean | nothing | 1.6 GB |
| ep09 | 54 passed | clean | nothing | 1.6 GB |
| ep10 | 57 passed | clean | nothing | 1.6 GB |
| ep11 | 62 passed | clean | nothing | 1.6 GB |
| ep12 | 67 passed | clean | nothing | 2.0 GB |

The Postgres tests make their own schema (`kb_test`), so they never touch the real policy tables. Tests use fake
embeddings and a fake model. The one test that needs a real model (the cross-encoder, ep10) runs only if the
model is already downloaded, so tests never download anything.

**Model answers are cached in git** (`data/llm_cache/`: 186 context lines, 40 HyDE passages, 14 rewrites, 161
graph extractions, 268 KB). Indexing, HyDE, the loop and the graph all re-run for $0 from a fresh clone.

**The golden set** (`data/golden.json`, ep09) has 40 questions, labelled by hand at section level (grade 2 =
answers it, 1 = helps): 7 keyword, 9 paraphrase, 7 vague, 7 airline, 3 stale, 7 multi. Two warnings for anyone who
quotes the numbers. The same person wrote the corpus and the questions. And with 40 questions, a difference under
about 0.02 is noise. Times are on a shared CPU, so read them as ratios, not absolutes.

## The corpus

`data/policies/`: 39 documents, 161 sections, 179 child chunks, about 5,600 words:
- 14 company documents: travel policy P-01–P-05 (matches `seed.json`), approvals and form TA-7, expenses, hotels,
  ground transport, insurance, trip changes, loyalty, special assistance, safety, groups, sustainability, FAQ,
  plus international travel (a PDF)
- 3 airlines × 5 topics (baggage, refunds, fare rules, loyalty, disruptions). Each airline has its own fare names
  (Saver/Flexi/Business, Lite/Flex/Prime, Value/Flexi/Business) and codes (YFX26, JA-CMP-1, …)
- 8 visa notes (UAE, Singapore, UK, USA, Schengen as a PDF, Thailand, Japan, Sri Lanka)
- 2 out-of-date versions with `valid_to` dates: Garuda Wings baggage 2025 (Saver had 15 kg, now 0 kg) and Jugnu Air
  refunds 2025 (₹3,000, now ₹3,500)
- 5 PDFs (`scripts/make_policy_pdfs.py`, fpdf2, fixed creation date so the bytes are the same on every run): a
  running header and a "Page x of y" footer, headings only as bigger bold text, and one table (Sagar fare rules)

## ep08: RAG pipeline

`python cli.py ep08 index | search | ask | desk | explain`.

**Indexing** (re-index by content hash; the hash includes `PIPELINE` = model + chunk size + context version):

| Run | new / changed / unchanged / deleted | Chunks written | Context lines (model) | Time | Cost |
|---|---|---|---|---|---|
| first run, empty database | 39 / 0 / 0 / 0 | 179 | 179 calls | 232.2 s | $0.01655 |
| embedding model changed → `PIPELINE` changed → everything again | 39 / 0 / 0 / 0 | 179 | 179 from the cache | 39.7 s | $0 |
| nothing changed | 0 / 0 / 39 / 0 | 0 | 0 | 0.0 s | $0 |
| PDF table text changed, all 5 PDFs rebuilt | 0 / 5 / 34 / 0 | 33 | 7 calls, 26 cached | 25.2 s | $0.00076 |
| one sentence of `co-faq.md` edited | 0 / 1 / 38 / 0 | 4 | 4 calls | 14.4 s | $0.00034 |
| the edit reverted | 0 / 1 / 38 / 0 | 4 | 4 from the cache | 9.9 s | $0 |

Contextual retrieval costs **$0.092 per 1,000 chunks** here (about 600 tokens in, 50 out each). Indexing
time is almost all the model calls, one after another (about 1.3 s each). Editing one sentence re-contextualised
**every** chunk of that document, because the prompt contains the whole document. So a re-index pays per changed
document, not per changed chunk.

Search: 22 ms (vector, top 5 sections), after the embedding model has loaded (8 s the first time in a process).

| `ask` (ep08 retrieval: vector only) | Sections found (top 3) | Cited | Made up | Tokens in / out | Time | Cost |
|---|---|---|---|---|---|---|
| "Can I expense airport lounge access?" | p-05, co-loyalty upgrades, jg-loyalty lounges | p-05 ×2, jg-loyalty#lounges | none | 1,533 / 526 | 12.1 s | $0.00042 |
| "How many kilos of checked luggage … Garuda Wings Saver?" | **gw-baggage-2025** first, then gw-baggage | both versions | none | 1,422 / 758 | 12.9 s | $0.00052 |
| "Is our company travel insurance enough for a Schengen visa?" | visa-schengen insurance, co-insurance international | 5 sections | none | 1,501 / 692 | 12.1 s | $0.00050 |
| `desk`: "Can a staff member expense an ₹800 seat on Jugnu Air?" | 2 parallel `search_policies` calls | p-05, jg-fare-rules seats | – | 2,506 / 423 | 12.0 s | $0.00046 |

The desk answered "₹600 covered, ₹200 is yours", which is correct. The Garuda question is the **stale-document
trap**: the 2025 version ranked first, and the model hedged ("the sources don't say which applies to your travel
date"). ep09's date filter fixes it. With the final retrieval (ep11), the same question cites only the current
document: "no checked baggage from 1 April 2026".

`explain`: on 179 rows Postgres does a **Seq Scan + Sort** and ignores the HNSW index. It uses it
(`Index Scan using policy_chunks_hnsw`) only with `SET enable_seqscan = off`. That is correct for a table this
small. Shown with `EXPLAIN (GENERIC_PLAN, COSTS OFF)`, so no 384-number vector literal floods the terminal.

## ep09: hybrid search, filters, metrics

`python cli.py ep09 eval` (all rows in `runtime/eval-ep09.json`):

| method | recall@5 | MRR | nDCG@10 | ms p50 |
|---|---|---|---|---|
| vector, chunk text only | 0.866 | 0.828 | 0.820 | 25.2 |
| vector, model's context line (contextual retrieval) | 0.884 | 0.858 | 0.840 | 25.9 |
| **vector, "title > heading" + chunk** (the default) | 0.890 | 0.912 | 0.863 | 37.1 |
| Postgres FTS, all words (`websearch_to_tsquery`) | **0.100** | 0.125 | 0.116 | 0.2 |
| Postgres FTS, any word (`ts_rank_cd`) | 0.728 | 0.668 | 0.656 | 2.1 |
| BM25, by hand in SQL | 0.770 | 0.718 | 0.717 | 3.2 |
| hybrid (vector + BM25, RRF k=60) | 0.895 | 0.884 | 0.857 | 26.7 |
| vector + filters | 0.903 | **0.938** | **0.886** | 21.6 |
| BM25 + filters | 0.790 | 0.743 | 0.738 | 3.5 |
| hybrid + filters | 0.895 | 0.909 | 0.877 | 32.8 |

nDCG@10 by kind:

| method | airline | keyword | multi | paraphrase | stale | vague |
|---|---|---|---|---|---|---|
| vector | 0.977 | 0.935 | 0.748 | 0.947 | 0.754 | 0.731 |
| BM25 | 0.870 | **0.971** | 0.645 | 0.663 | 0.754 | 0.438 |
| hybrid | 0.922 | 0.940 | 0.775 | 0.973 | 0.754 | 0.684 |
| hybrid + filters | 0.922 | 0.940 | 0.787 | 0.971 | **1.000** | 0.684 |

What it says:
- **Filters do the most**: stale questions go from 0.754 to 1.000, and vector + filters is the best single row.
- **BM25 by hand beats Postgres's own ranking** (0.717 vs 0.656 nDCG). `ts_rank_cd` has no IDF. BM25 wins on keyword
  questions (0.971) and loses badly on vague ones (0.438).
- **Hybrid barely beats vector on this corpus** (0.857 vs 0.863 without filters, 0.877 vs 0.886 with them). RRF
  gives BM25's weaker list an equal vote. Say so on camera. Hybrid still wins on keyword and multi questions, and a
  bigger corpus with more codes would favour it more.
- **The model's context line lost to a free "title > heading" prefix** (MRR 0.858 vs 0.912). Our documents have
  descriptive titles and headings, which is most of what the context line adds. The context line is still in the
  BM25 text (`tsv` = heading + context + text).

**Embedding model choice** (`python scripts/compare_embedders.py`, exact search in numpy, nDCG@10 / MRR):

| model (CPU, 384 numbers) | chunk only | context line | title > heading |
|---|---|---|---|
| all-MiniLM-L6-v2 (cached) | 0.730 / 0.745 | 0.769 / 0.790 | 0.843 / 0.876 |
| bge-small-en-v1.5 (with its query instruction) | 0.771 / 0.764 | 0.807 / 0.830 | 0.839 / 0.896 |
| e5-small-v2 (query: / passage:) | 0.716 / 0.690 | 0.809 / 0.837 | 0.822 / 0.868 |
| **gte-small** | **0.816 / 0.820** | **0.844 / 0.864** | **0.858 / 0.915** |

`thenlper/gte-small` is best in all three columns. It needs no query prefix and is the same size and speed class
as MiniLM, so `kb.EMBED_MODEL` uses it.

**HNSW + filter** (`ep09 hnsw-filter`): there are 31 visa chunks and we ask for 20 with `topic = 'visa'`. With
`enable_seqscan = off` and `hnsw.ef_search = 20`, the search returns **17 rows**, because HNSW finds 20 nearest
first and filters afterwards. `SET hnsw.iterative_scan = relaxed_order` (pgvector 0.8+) returns 20.

## ep10: cross-encoder re-ranking

`python cli.py ep10 eval` (re-rankers loaded in 19.9 s; `runtime/eval-ep10.json`):

| method | recall@5 | MRR | nDCG@10 | ms p50 | ms p95 |
|---|---|---|---|---|---|
| vector (ep09) | 0.890 | 0.912 | 0.863 | 49.5 | 111.0 |
| hybrid + filters (ep09) | 0.895 | 0.909 | 0.877 | 51.3 | 311.8 |
| vector top 50 → MiniLM-L6 CE | 0.867 | 0.895 | 0.859 | 570.8 | 706.1 |
| vector top 100 → MiniLM-L6 CE | 0.867 | 0.895 | 0.859 | 1,216.9 | 1,422.2 |
| hybrid + filters top 20 → MiniLM-L6 CE | 0.880 | 0.920 | 0.884 | 342.3 | 441.0 |
| hybrid + filters top 50 → MiniLM-L6 CE | 0.880 | 0.920 | 0.885 | 746.0 | 996.5 |
| hybrid + filters top 50 → TinyBERT-L2 CE | 0.898 | 0.873 | 0.836 | 88.5 | 119.4 |
| hybrid + filters top 50 → bge-reranker-base | 0.872 | 0.931 | 0.873 | 4,569.8 | 5,906.1 |

Here the honest finding is that the gap is small. Re-ranking hybrid + filters adds +0.008 nDCG and +0.011 MRR,
for about 7x the latency (340 ms vs 51 ms at top 20). It helps multi (0.787 → 0.829) and keyword (0.940 → 0.971)
questions and costs a little recall@5. The MS MARCO cross-encoders were trained on web search, and gte-small with
title prefixes is already strong on 179 chunks. Re-ranking the top 20 is as good as the top 50 at half the time.
Top 100 is pointless at this corpus size, since it is more than half the library. TinyBERT is fast but worse.
bge-reranker-base (278M) is 13x slower than MiniLM and no better. The by-hand cross-encoder (`transformers`,
`[CLS] q [SEP] passage`, logit 0) gives the same scores as `CrossEncoder.predict` (test, abs 1e-4).

**Latency trap:** the first real `predict` in a process took 4.9 s for 63 pairs. Warming up with a one-pair batch
didn't help, but a warm-up batch of 32 realistic-length pairs did. The CLI does that now.

## ep11: HyDE + agentic RAG

`python cli.py ep11 eval` (`runtime/eval-ep11.json`):

| method | recall@5 | MRR | nDCG@10 | ms p50 | ms p95 |
|---|---|---|---|---|---|
| vector (ep09) | 0.890 | 0.912 | 0.863 | – | – |
| HyDE vector | 0.852 | 0.904 | 0.842 | 1,729.7* | 2,995.2* |
| hybrid + filters (ep09) | 0.895 | 0.909 | 0.877 | 30.1 | 43.8 |
| HyDE hybrid + filters (BM25 keeps the real question) | 0.903 | 0.951 | 0.907 | 81.0 | 109.3 |
| hybrid + filters top 20 → CE (ep10) | 0.880 | 0.920 | 0.884 | 328.9 | 480.1 |
| HyDE hybrid + filters top 20 → CE | 0.880 | 0.933 | 0.896 | 386.9 | 467.6 |
| **loop: CE grade, rewrite when weak** | **0.950** | **0.988** | **0.921** | 337.7 | 4,816.7 |

\* includes the HyDE model call (first time). Later rows used the cached passage. A live HyDE search costs one
model call, about 1.7 s and $0.0001.

| nDCG@10 by kind | airline | keyword | multi | paraphrase | stale | vague |
|---|---|---|---|---|---|---|
| vector | 0.977 | 0.935 | 0.748 | 0.947 | 0.754 | 0.731 |
| HyDE vector | 0.939 | **0.891** | 0.728 | **0.870** | 1.000 | 0.709 |
| HyDE hybrid + filters | 0.925 | 0.988 | 0.834 | 0.927 | 1.000 | 0.815 |
| loop | 0.915 | 0.971 | 0.829 | 0.985 | 1.000 | **0.854** |

- **HyDE alone hurts exact questions, as the research predicted.** Keyword drops from 0.935 to 0.891 and
  paraphrase from 0.947 to 0.870, because the made-up passage invents its own codes and numbers. Put on the vector
  side of hybrid (BM25 keeps the question's real words), it is the best single-pass method: 0.907.
- **The loop is the best row.** It rewrote 9 of 40 questions (all with a best cross-encoder logit below 0) and
  lifted vague questions from 0.702 to 0.854. It made 14 rewrite calls. The whole eval made 51 model calls,
  **$0.00538**. Caveat: the threshold (logit 0 = "more likely no than yes") was chosen after looking at the score
  distribution on this same golden set. It is a round, principled number, but it is not held out.
- The rewrites are worth showing on screen: "Twelve of us are going to the offsite in Goa" →
  "group booking policy for travel of 12 or more employees…". One came back with markdown (`**Query:** …`) and
  still worked.

**Retrieval as a tool** (`python cli.py ep11 desk-eval`): the policy desk agent (`create_agent` +
`search_policies` + `ToolCallLimitMiddleware(tool_name="search_policies", run_limit=3)`) on all 40 questions. Its
retrieved list is every search result in the order it saw them:

| | recall@5 | MRR | nDCG@10 | ms p50 | ms p95 | model calls | tokens in / out | cost |
|---|---|---|---|---|---|---|---|---|
| policy desk agent | 0.901 | 0.948 | 0.898 | 3,200 | 5,648 | 82 | 78,317 / 12,624 | **$0.01414** |

It searched twice on 8 of 40 questions and never hit the cap of 3. That is worse than the graph loop (0.921) at
10x the time, and it pays for a model call every turn. The loop's decision costs $0 when the evidence is good.
Course 1's LLM-graded loop isn't in this repo, so it was not re-run. The research's "compare with C1's fixed loop
on 20 questions" is replaced by this agent-vs-graph comparison on 40.

`ep11 loop "My suitcase never came out on the belt."`: retrieve (best −10.42) → rewrite → retrieve (best 3.80) →
a cited answer covering the Garuda PIR, delivery, and the Suraksha claim within 7 days. Search $0.00005, answer
$0.00066, 9.8 s.

## ep12: GraphRAG and ColBERT

**Graph build** (`ep12 graph-build`): 161 sections → **840 entities, 1,012 relations**, 161 calls, **$0.03934**,
336.5 s. The entities in the most sections: yatradesk (27), garuda wings (23), jugnu air (21), sagar airways (17).
`ep12 graph "lounge access"` shows what the graph is good at: gold tier / platinum tier / sagar miles sapphire
-includes-> lounge access, jugnu air -does_not_include-> lounge access, expense claim -forbids-> lounge access.

**ColBERT** (`ep12 colbert`): `lightonai/GTE-ModernColBERT-v1` encodes 179 chunks into 8,082 token vectors of 128
numbers in 21.6 s (43 s while another job was running). The PLAID index builds in 2.3 s and takes 5.5 MB. The
by-hand MaxSim and PLAID agree up to PLAID's 4-bit compression (scores within 0.02, neighbours sometimes swap).
In a quick check, `answerai-colbert-small-v1` (33M) scored nDCG 0.871 / MRR 0.908 against GTE-ModernColBERT's
0.898 / 0.950, so we use the bigger one.

**The final table** (`python cli.py ep12 eval`, every LLM answer from the cache, 0 model calls,
`runtime/eval-ep12.json`):

| method | recall@5 | MRR | nDCG@10 | ms p50 | ms p95 |
|---|---|---|---|---|---|
| vector | 0.890 | 0.912 | 0.863 | 26.6 | 45.6 |
| BM25 | 0.770 | 0.718 | 0.717 | 2.9 | 4.3 |
| hybrid + filters | 0.895 | 0.909 | 0.877 | 27.4 | 36.2 |
| hybrid + filters top 20 → CE | 0.880 | 0.920 | 0.884 | 339.5 | 496.4 |
| HyDE hybrid + filters | 0.903 | 0.951 | 0.907 | 76.6 | 109.8 |
| **loop (ep11)** | **0.950** | **0.988** | **0.921** | 401.8 | 1,244.6 |
| ColBERT, MaxSim by hand | 0.891 | 0.950 | 0.898 | 52.7 | 68.7 |
| ColBERT, PyLate PLAID | 0.891 | 0.950 | 0.900 | 62.8 | 89.1 |
| ColBERT + filters | 0.891 | 0.963 | 0.910 | 62.5 | 94.5 |
| graph walk, 1 hop | 0.647 | 0.625 | 0.602 | 54.9 | 91.0 |
| graph walk, 2 hops | 0.589 | 0.598 | 0.545 | 55.3 | 77.1 |
| graph + filters | 0.668 | 0.640 | 0.618 | 51.2 | 67.9 |
| graph + hybrid + filters (RRF) | 0.858 | 0.838 | 0.792 | 81.3 | 93.3 |
| ColBERT + hybrid + filters (RRF) | 0.916 | 0.954 | 0.901 | 94.1 | 163.0 |

| nDCG@10 by kind | airline | keyword | multi | paraphrase | stale | vague |
|---|---|---|---|---|---|---|
| vector | 0.977 | 0.935 | 0.748 | 0.947 | 0.754 | 0.731 |
| hybrid + filters | 0.922 | 0.940 | 0.787 | 0.971 | 1.000 | 0.684 |
| loop (ep11) | 0.915 | 0.971 | 0.829 | 0.985 | 1.000 | 0.854 |
| ColBERT + filters | 0.942 | 0.947 | 0.788 | 0.971 | 1.000 | 0.845 |
| graph + filters | 0.655 | 0.623 | 0.480 | 0.653 | 0.772 | 0.604 |
| graph + hybrid + filters | 0.869 | 0.854 | 0.629 | 0.731 | 1.000 | 0.803 |

Where each one wins or loses:
- **ColBERT is the best single model**: 0.910 nDCG with filters, at 63 ms, with no model call. It beats the
  bi-encoder on vague questions (0.845 vs 0.731) because each question token must find a matching token. On multi
  questions it only ties hybrid + filters (0.788 vs 0.787).
- **The loop is the best overall** (0.921, MRR 0.988), but it pays a model call on 9 of 40 questions, and its p95
  is over a second.
- **GraphRAG loses almost everywhere, even on the multi questions it was meant for** (0.480 vs vector's 0.748). It
  wins the one question built for it: q33, "which airlines give their top-tier members lounge access", 0.70 vs
  vector 0.58. It ties q38. As an extra RRF signal it **drags hybrid down** (0.877 → 0.792). The reasons are visible
  in the tables:
  - Entity resolution: the model wrote "gold tier" where the prompt asked for "Garuda Club Gold", so tiers of
    different airlines don't stay apart.
  - Hub entities: "yatradesk" is in 27 sections and "airline" turns up as a seed.
  - The seeds come from entity-name embeddings, which match generic names such as "flight" and "airline meals".
  - A second hop makes it worse (0.545), because the hubs connect everything.
  The next fixes are seeds above a similarity cut and no hubs as seeds, but they are tuning on the test set, so
  they were not made. On a 39-document library whose questions one good chunk answers, a graph is the wrong tool.

## API differences from the research (§3, §4, §5), checked in the installed source

- **§5 said fastembed for CPU embeddings.** We use sentence-transformers, because PyLate (ep12) needs it and torch
  anyway, and one stack is simpler.
- **PyLate 1.6.0 pins the stack:** `sentence-transformers==5.3.0`, `transformers<=5.3.0`, and
  `fast-plaid<=1.4.6.2110`, which pins `torch==2.11.0`. The latest torch is 2.16.0. So torch 2.11.0 is pinned from
  ep08 on, so every tag shares one stack. On Linux it comes from PyTorch's CPU index (`--extra-index-url`), with
  a `sys_platform` marker for other systems.
- **PyLate's PLAID now runs on fast-plaid** (`indexes.PLAID(index_folder, index_name, override, use_fast=True,
  nbits=4, …)`). The Stanford-backend parameters are deprecated. The API is `add_documents(documents_ids,
  documents_embeddings)` and `retrieve.ColBERT(index).retrieve(queries_embeddings, k)` → per query
  `[{"id", "score"}]`. `models.ColBERT.encode(texts, is_query=…)` returns one `(tokens, 128)` numpy array per text.
  RAGatouille is not needed, as §3 said.
- **sentence-transformers 5.3** has `encode_query` / `encode_document`, but gte-small and bge-small ship with empty
  prompts, so bge's query instruction has to be added by hand (`scripts/compare_embedders.py`).
  `CrossEncoder.predict` on the ms-marco models returns raw logits, the same as the by-hand forward pass.
- **transformers 5.3 prints a "LOAD REPORT" table** (`embeddings.position_ids UNEXPECTED`) and progress bars for
  every model. `kb.quiet_transformers()` turns them off. Without it the terminal is unreadable on camera.
- **pgvector 1.0.0** (Docker image) and `pgvector` 0.5.1 (Python, `register_vector(conn)` for psycopg 3):
  `hnsw.iterative_scan` and `hnsw.ef_search` work as documented for 0.8+.
- **Haiku 5.5 on OpenRouter reasons by default.** The hidden reasoning tokens count against `max_tokens` and are
  billed as output. The first graph extraction came back `finish_reason="length"`: 1,184 of its 1,500 tokens were
  reasoning, and the JSON was cut off in the middle. `extra_body={"reasoning": {"enabled": False}}` (or
  `{"effort": "none"}`) turns reasoning off: 0 reasoning tokens, and the cost per section halved
  ($0.00079 → $0.00039). `llm.chat(reasoning=False)` does this, and `llm_cache` never saves a cut-off answer.
  **This also means the M1 and ep08–ep11 output-token counts include reasoning.** The costs are still right,
  because reasoning is billed as output.
- §4 said a 60-question golden set. The brief asked for about 40, and 40 were built.
- §4 ep11 said to compare with Course 1's fixed loop. See ep11: we compared the agent and the graph instead.
- LangChain retrievers (`langchain-classic`) are not used. Every retrieval step is our own code, as the "build by
  hand" rule asks.

## Bugs and surprises worth keeping on camera

1. **The stale document wins** (ep08): Garuda's 2025 baggage rule ranks above the 2026 one, and the model hedges.
   One `valid_on` filter fixes it (ep09: stale nDCG 0.754 → 1.000).
2. **PDF tables lose their columns** (ep08). `extract_text()` gives "Change fee INR 2,500 + fare difference Free up
   to 24 h…". Rebuilt row by row from pypdf's visitor positions as "Change fee, Value (SVR): INR 2,500 …". Wrapped
   (vertically centred) cells come out as separate lines above their row, so the PDF's cells are kept short. That
   is the next parsing problem to show.
3. **`websearch_to_tsquery` is AND** (ep09): a natural question needs every word in one chunk, giving recall@5
   0.100.
4. **`ts_rank` has no IDF** (ep09). BM25 in SQL beats it.
5. **Postgres ignores the HNSW index on 179 rows** (ep08 `explain`), which is correct. HNSW plus a filter returns
   17 of 20 rows (ep09 `hnsw-filter`).
6. **The paid context line lost to a free title prefix** (ep09). And one edited sentence re-contextualises the
   whole document (ep08).
7. **The cross-encoder's gain is small here** (ep10) at 7x the latency. Its first batch takes 4.9 s.
8. **The loop that never escaped "weak"** (ep11): scoring each attempt against the original question kept
   "my suitcase never came out on the belt" at −10.42 whatever the rewrite found. The fix is to score each attempt
   against its own query. A second identical rewrite came back from the cache (same prompt), so the prompt now
   lists the queries already tried.
9. **Reasoning tokens truncated the JSON** (ep12, above).
10. **A real contradiction** (ep08 smoke): after "20 minutes" was edited to "30 minutes" in the FAQ, the answer said
    "a standard hold lasts 30 minutes … for trips that need approval, the hold lasts only 20 minutes". It cited both
    documents, which is right. Two policies disagreed.
11. **GraphRAG's honest loss** (ep12). Show the "gold tier" entity and the hub counts.

## Spend

The key's `usage_daily` went from $0.1418 before the first M2 call to $0.2262 after the last: **$0.084**. Other
jobs share the key, so that is an upper bound. By item: graph extraction $0.0393, policy-desk eval $0.0141,
context lines $0.0177 (all runs), HyDE + rewrites $0.0054, `ask`/`desk`/loop demos about $0.006, extraction
trials $0.0024. The guard (`budget.py` and `code/blender-scene/spike/budget.py`) ran before every batch. The
highest reading was $0.226.

## Things to know for filming

- `docker compose up -d postgres`, then `python cli.py ep08 index`. From a fresh clone it costs $0, because the
  context lines are in `data/llm_cache/`. Delete `data/llm_cache/context.json` to film the paid run (about $0.017,
  4 minutes).
- `ep09 search` takes the text before the options: `python cli.py ep09 search "TDAC?" --method bm25`.
- Model downloads the first time: gte-small (~70 MB), ms-marco MiniLM cross-encoder (~90 MB), GTE-ModernColBERT
  (~600 MB). `ep10 eval` also uses TinyBERT and bge-reranker-base (1.1 GB).
- `ep12 eval` and `ep12 colbert` re-encode all chunks with ColBERT each time (20–45 s). The PLAID index is in
  `runtime/colbert/` (gitignored).
- The metrics are deterministic, given the same index and the cached model answers. Only the times change between
  runs. Exact search in numpy (`compare_embedders.py`) and pgvector differ in the third decimal (float rounding).

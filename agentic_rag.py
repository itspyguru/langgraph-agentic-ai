"""ep11: HyDE, and agentic RAG: retrieval that notices weak evidence and tries again.

HyDE (Hypothetical Document Embeddings): a question and the passage that answers it are worded differently.
So ask the model to write a made-up answer first, and search with the made-up answer's embedding. It reads like
a policy, so it lands next to policies. The facts in it are invented, and that is fine: we only search with it.

Agentic RAG: Course 1's loop graded documents with the model. Here the grade is free: the ep10 cross-encoder
score of the best chunk. Below 0 (the cross-encoder's "more likely no than yes"), the graph rewrites the
question and searches again, at most twice. Each attempt's chunks are scored against the query that found them,
and the attempts are merged, best score first, so a rewrite can add evidence but not push good evidence out.
(Scoring every attempt against the original question looked safer, but then a colloquial question that the
cross-encoder can't match stays "weak" whatever the rewrite finds: "my suitcase never came out on the belt"
scored -10.4 against the very section that answers it.)"""
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

import hybrid
import kb
import llm_cache
import rerank

WEAK_BELOW = 0.0     # cross-encoder logit of the best chunk
MAX_REWRITES = 2
CANDIDATES = 20

HYDE_PROMPT = """Write a short passage, two or three sentences, from a company travel policy or an airline's \
rules, that answers this question. Invent plausible details. Write only the passage.

Question: {question}"""

REWRITE_PROMPT = """A traveller asked YatraDesk's policy library a question, and the search found only weak \
matches. Rewrite the question as a search query in the words a travel policy or an airline's rules would use. \
Name the topic (baggage, refunds, fare rules, loyalty, delays, visas, hotels, expenses, approvals) if you can \
tell. Answer with the query only.

Question: {question}
Weak matches it found: {headings}
Queries already tried: {tried}"""


def hyde_passage(question, spend=None, chat=None):
    return llm_cache.ask("hyde", HYDE_PROMPT.format(question=question), spend, chat)


def hyde_vector_search(conn, question, k=50, filters=None, spend=None, chat=None):
    """Search with the made-up answer's embedding."""
    passage = hyde_passage(question, spend, chat)
    vector = kb.embed_documents([passage])[0]
    return hybrid.vector_search(conn, question, k, filters, vector=vector)


def hyde_hybrid_search(conn, question, k=50, filters=None, spend=None, chat=None):
    """BM25 keeps the real question (its exact words and codes), the vector side uses HyDE."""
    return hybrid.rrf(hyde_vector_search(conn, question, k, filters, spend, chat),
                      hybrid.bm25_search(conn, question, k, filters))


class RagState(TypedDict):
    question: str                 # what the traveller asked, never changed
    query: str                    # what we search with this time
    chunks: list                  # every chunk found so far, best cross-encoder score first
    rewrites: Annotated[list, operator.add]
    steps: Annotated[list, operator.add]


def build(conn, spend=None, chat=None):
    """retrieve -> grade -> (rewrite -> retrieve) or END. The conditional edge is the agent's only decision."""

    def retrieve(state):
        filters = hybrid.filters_for(state["question"])
        found = hybrid.hybrid_search(conn, state["query"], CANDIDATES, filters)
        scored = rerank.rerank(state["query"], found)              # scored against the query that found them
        merged = {}
        for chunk in state.get("chunks", []) + scored:
            if chunk["id"] not in merged or chunk["score"] > merged[chunk["id"]]["score"]:
                merged[chunk["id"]] = chunk
        chunks = sorted(merged.values(), key=lambda chunk: chunk["score"], reverse=True)
        return {"chunks": chunks, "steps": [f"retrieve({state['query']!r}) best={chunks[0]['score']:.2f}"]}

    def route(state):
        if state["chunks"][0]["score"] >= WEAK_BELOW:
            return "enough"
        if len(state["rewrites"]) >= MAX_REWRITES:
            return "give_up"
        return "rewrite"

    def rewrite(state):
        headings = []
        for chunk in kb.top_sections(state["chunks"], 3):
            headings.append(f"{chunk['title']} > {chunk['heading']}")
        tried = [state["question"]] + state["rewrites"]
        prompt = REWRITE_PROMPT.format(question=state["question"], headings=" / ".join(headings),
                                       tried=" / ".join(tried))
        query = llm_cache.ask("rewrite", prompt, spend, chat)
        return {"query": query, "rewrites": [query], "steps": [f"rewrite -> {query!r}"]}

    builder = StateGraph(RagState)
    builder.add_node("retrieve", retrieve)
    builder.add_node("rewrite", rewrite)
    builder.add_edge(START, "retrieve")
    builder.add_conditional_edges("retrieve", route, {"enough": END, "give_up": END, "rewrite": "rewrite"})
    builder.add_edge("rewrite", "retrieve")
    return builder.compile()


def run(graph, question):
    return graph.invoke({"question": question, "query": question, "chunks": [], "rewrites": [], "steps": []})

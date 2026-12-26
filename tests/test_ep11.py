"""ep11: the loop graph with fake search, fake cross-encoder and fake model, HyDE's vector, the search cap."""
import numpy as np

import agentic_rag
import hybrid
import kb
import llm_cache
import multi_agent
from conftest import fake_chat
from fake_llm import ScriptedModel, tool_call


def chunk(chunk_id, score):
    return {"id": chunk_id, "doc_id": "d", "title": "T", "section_id": f"d#{chunk_id}", "heading": "H",
            "text": "t", "score": score}


def fake_search(monkeypatch, scores_by_query):
    """hybrid_search returns one chunk per query, and the "cross-encoder" gives it the score we choose."""
    monkeypatch.setattr(hybrid, "hybrid_search", lambda conn, query, k, filters: [chunk(query, 0)])
    monkeypatch.setattr(agentic_rag.rerank, "rerank",
                        lambda query, chunks: [{**c, "score": scores_by_query.get(query, -5.0)} for c in chunks])


def test_weak_evidence_is_rewritten_once_then_enough(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path)
    prompts = []
    fake_search(monkeypatch, {"context 1": 4.0})       # the rewritten query (the fake model's 1st reply) is strong
    graph = agentic_rag.build(None, chat=fake_chat(prompts))
    state = agentic_rag.run(graph, "my bag never came")
    assert state["rewrites"] == ["context 1"]
    assert [step.split("(")[0] for step in state["steps"]] == ["retrieve", "rewrite -> 'context 1'", "retrieve"]
    assert state["chunks"][0]["score"] == 4.0          # the strong chunk is first, the weak one is kept after it
    assert len(state["chunks"]) == 2


def test_gives_up_after_two_rewrites(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path)
    prompts = []
    fake_search(monkeypatch, {})
    graph = agentic_rag.build(None, chat=fake_chat(prompts))
    state = agentic_rag.run(graph, "something the library does not cover")
    assert len(state["rewrites"]) == agentic_rag.MAX_REWRITES
    assert "Queries already tried: something the library does not cover / context 1" in prompts[1]


def test_strong_evidence_needs_no_model_call(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path)
    prompts = []
    fake_search(monkeypatch, {"What is the TDAC?": 3.7})
    state = agentic_rag.run(agentic_rag.build(None, chat=fake_chat(prompts)), "What is the TDAC?")
    assert state["rewrites"] == []
    assert prompts == []


def test_hyde_searches_with_the_made_up_answer(monkeypatch, tmp_path):
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path)
    embedded = []
    searched = []

    def embed(texts):
        embedded.extend(texts)
        return np.ones((len(texts), kb.DIMENSIONS))

    monkeypatch.setattr(kb, "embed_documents", embed)
    monkeypatch.setattr(hybrid, "vector_search",
                        lambda conn, query, k, filters, vector=None: searched.append(vector) or [])
    agentic_rag.hyde_vector_search(None, "my bag never came", chat=fake_chat([]))
    assert embedded == ["context 1"]                   # the passage, not the question
    assert searched[0] is not None


def test_the_policy_desk_searches_at_most_three_times():
    searches = []

    def search_policies(query: str) -> dict:
        """Search the policy library."""
        searches.append(query)
        return {"query": query, "count": 0, "sections": []}

    replies = []
    for number in range(4):
        replies.append(tool_call("search_policies", {"query": f"try {number}"}, f"s{number}"))
    replies.append("I could not find it.")
    agent = multi_agent.make_policy_agent(ScriptedModel(replies=replies), search_tool=search_policies)
    state = agent.invoke({"messages": [("user", "?")]}, config={"recursion_limit": 100})
    assert searches == ["try 0", "try 1", "try 2"]     # the fourth search was blocked by ToolCallLimitMiddleware
    blocked = [m for m in state["messages"] if m.type == "tool"][-1]
    assert "limit" in str(blocked.content).lower()

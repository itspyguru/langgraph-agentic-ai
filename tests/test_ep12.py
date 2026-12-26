"""ep12: MaxSim by hand, PLAID agrees with it, the graph from (fake) model answers, the walk, filters after."""
import json
import types

import numpy as np

import colbert
import docs_parse
import graphrag
import kb
from conftest import fake_vectors, needs_postgres


def test_maxsim_adds_each_question_tokens_best_match():
    question = np.array([[1.0, 0.0], [0.0, 1.0]])
    chunk = np.array([[0.9, 0.1], [0.2, 0.8], [0.5, 0.5]])
    assert colbert.maxsim(question, chunk) == 0.9 + 0.8


def test_plaid_index_finds_what_maxsim_finds(monkeypatch, tmp_path):
    monkeypatch.setattr(colbert, "INDEX_DIR", tmp_path)
    rng = np.random.default_rng(7)
    chunks = []
    embeddings = []
    for number in range(40):
        chunks.append({"id": number, "section_id": f"d#{number}", "doc_id": "d"})
        tokens = rng.normal(size=(12, 16)).astype(np.float32)
        embeddings.append(tokens / np.linalg.norm(tokens, axis=1, keepdims=True))
    question = embeddings[17][:4]                       # four tokens taken from chunk 17
    monkeypatch.setattr(colbert, "encode_question", lambda text: question)
    index = colbert.build_index(chunks, embeddings)
    by_hand = colbert.search_by_hand("q", chunks, embeddings, 5)
    plaid = colbert.search_index(index, "q", {chunk["id"]: chunk for chunk in chunks}, 5)
    assert by_hand[0]["id"] == plaid[0]["id"] == 17


def test_parse_graph_takes_fenced_json_and_survives_broken_json():
    fenced = '```json\n{"entities": [{"name": "Jugnu Air", "type": "airline"}], "relations": []}\n```'
    assert graphrag.parse_graph(fenced)["entities"][0]["name"] == "Jugnu Air"
    assert graphrag.parse_graph('{"entities": [{"name": "cut off') == {"entities": [], "relations": []}


def graph_answer(prompt):
    """A fake extraction: Garuda and Sagar tiers include lounge access, Jugnu Air has no lounges."""
    if "Section: Sapphire benefits" in prompt:
        names = [("Sagar Miles Sapphire", "loyalty_tier"), ("lounge access", "benefit")]
        relations = [("Sagar Miles Sapphire", "includes", "lounge access")]
    elif "Document: Garuda Club" in prompt and "Section: Tier benefits" in prompt:
        names = [("Garuda Club Gold", "loyalty_tier"), ("Lounge Access", "benefit")]
        relations = [("Garuda Club Gold", "includes", "Lounge Access")]
    else:
        names = [("Jugnu Air", "airline")]
        relations = []
    return json.dumps({
        "entities": [{"name": name, "type": kind} for name, kind in names],
        "relations": [{"source": s, "relation": r, "target": t} for s, r, t in relations],
    })


@needs_postgres
def test_graph_walk_joins_sections_through_a_shared_entity(kb_schema, tmp_path, monkeypatch):
    library = tmp_path / "policies"
    library.mkdir()
    for name in ("sg-loyalty.md", "gw-loyalty.md", "jg-baggage.md"):
        (library / name).write_text((docs_parse.POLICY_DIR / name).read_text())

    def chat(messages, tools=None, reasoning=True):
        return types.SimpleNamespace(content=graph_answer(messages[0]["content"])), {"cost": 0.0}

    kb.reindex(kb_schema, library, chat=lambda messages, tools=None, reasoning=True: (
        types.SimpleNamespace(content="context"), {"cost": 0.0}))
    monkeypatch.setattr(kb, "embed_query", lambda text: fake_vectors([text])[0])
    counts = graphrag.build(kb_schema, chat=chat)
    assert counts["entities"] == 4         # "Lounge Access" and "lounge access" are one entity
    found = graphrag.graph_search(kb_schema, "Who gets lounge access?", hops=1)
    sections = [section["section_id"] for section in found]
    # both lounge sections first: they share "lounge access". (With four entities, all of them are seeds, so
    # Jugnu Air's sections come too, lower: "jugnu air" is in every one of them, so it weighs less.)
    assert set(sections[:2]) == {"sg-loyalty#sapphire-benefits", "gw-loyalty#tier-benefits"}
    links = graphrag.neighbours(kb_schema, "lounge access")
    assert {row["source"] for row in links} == {"sagar miles sapphire", "garuda club gold"}


@needs_postgres
def test_filters_after_colbert_keep_only_allowed_documents(kb_schema, tmp_path):
    library = tmp_path / "policies"
    library.mkdir()
    for name in ("jg-refunds.md", "jg-refunds-2025.md", "co-faq.md"):
        (library / name).write_text((docs_parse.POLICY_DIR / name).read_text())
    kb.reindex(kb_schema, library, contextual=False)
    found = [{"doc_id": "jg-refunds"}, {"doc_id": "jg-refunds-2025"}, {"doc_id": "co-faq"}]
    kept = colbert.keep(found, kb_schema, {"valid_on": "2027-02-02", "airline": "Jugnu Air"})
    assert [chunk["doc_id"] for chunk in kept] == ["jg-refunds", "co-faq"]

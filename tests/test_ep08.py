"""ep08: parsing, chunking, the LLM cache, citations, and the incremental re-index (real Postgres, own schema)."""
import hashlib
import types

import numpy as np
import psycopg
import pytest

import docs_parse
import kb
import llm_cache
import multi_agent
import rag
from fake_llm import ScriptedModel, tool_call


def postgres_is_up():
    try:
        psycopg.connect(kb.DB_URL, connect_timeout=2).close()
        return True
    except psycopg.OperationalError:
        return False


needs_postgres = pytest.mark.skipif(not postgres_is_up(), reason="docker compose up -d postgres")


def fake_vectors(texts):
    """Stand-in embeddings: the same text always gets the same unit vector. No model download in tests."""
    vectors = []
    for text in texts:
        seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
        vector = np.random.default_rng(seed).normal(size=kb.DIMENSIONS)
        vectors.append(vector / np.linalg.norm(vector))
    return np.array(vectors, dtype=np.float32)


def fake_chat(replies):
    def chat(messages, tools=None):
        replies.append(messages[0]["content"])
        message = types.SimpleNamespace(content=f"context {len(replies)}")
        return message, {"cost": 0.0001}
    return chat


def test_markdown_becomes_sections_with_metadata():
    document = docs_parse.parse_markdown(docs_parse.POLICY_DIR / "gw-refunds.md")
    assert document.meta["airline"] == "Garuda Wings"
    assert document.meta["valid_from"] == "2026-04-01"
    assert document.sections[0].section_id == "gw-refunds#cancelling-a-saver-fare"
    assert "₹1,500" in document.sections[1].text


def test_text_before_the_first_heading_is_an_intro_section():
    document = docs_parse.parse_markdown(docs_parse.POLICY_DIR / "visa-uae.md")
    assert document.sections[0].section_id == "visa-uae#intro"


def test_pdf_loses_header_and_footer_and_keeps_headings():
    document = docs_parse.parse_pdf(docs_parse.POLICY_DIR / "gw-baggage.pdf")
    assert document.meta["topic"] == "baggage"
    headings = [section.heading for section in document.sections]
    assert headings[0] == "Cabin baggage"
    assert "Page 1 of" not in document.body
    assert "Effective 1 April 2026" not in document.body    # the running header


def test_pdf_table_rows_become_sentences():
    document = docs_parse.parse_pdf(docs_parse.POLICY_DIR / "sg-fare-rules.pdf")
    table = [section for section in document.sections if section.heading == "Summary table"][0]
    assert "Cancellation, Value (SVR): INR 3,200, or 4,200 in last 24 h. Cancellation, Flexi (FLX):" in table.text


def test_child_chunks_keep_whole_sentences():
    text = "One two three four five. " * 20
    section = docs_parse.Section("x#y", "y", text.strip())
    chunks = docs_parse.child_chunks(section, max_words=12)
    for chunk in chunks:
        assert chunk.endswith(".")
        assert len(chunk.split()) <= 12
    assert " ".join(chunks) == text.strip()


def test_the_cache_pays_once(tmp_path, monkeypatch):
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path)
    prompts = []
    spend = llm_cache.Spend()
    first = llm_cache.ask("context", "where is this chunk?", spend, fake_chat(prompts))
    second = llm_cache.ask("context", "where is this chunk?", spend, fake_chat(prompts))
    assert first == second == "context 1"
    assert len(prompts) == 1
    assert (spend.calls, spend.cached) == (1, 1)


def test_citation_check_catches_made_up_sections():
    documents = [{"sections": [{"section_id": "co-travel-policy#p-05-meals-seats-and-lounges"}]}]
    text = "No [co-travel-policy#p-05-meals-seats-and-lounges], see also [co-lounges#rule-9]."
    good, bad = rag.check_citations(text, documents)
    assert good == ["co-travel-policy#p-05-meals-seats-and-lounges"]
    assert bad == ["co-lounges#rule-9"]


def test_policy_desk_agent_searches_the_library():
    searches = []

    def search_policies(query: str) -> dict:
        """Search the policy library."""
        searches.append(query)
        return {"query": query, "count": 1, "sections": [{"section_id": "co-travel-policy#p-05", "text": "No."}]}

    model = ScriptedModel(replies=[tool_call("search_policies", {"query": "lounge"}), "No [co-travel-policy#p-05]."])
    agent = multi_agent.make_policy_agent(model, search_tool=search_policies)
    state = agent.invoke({"messages": [("user", "Can I expense a lounge?")]})
    assert searches == ["lounge"]
    assert state["messages"][-1].content == "No [co-travel-policy#p-05]."


@pytest.fixture
def test_schema(monkeypatch, tmp_path):
    """Our own schema and cache folder, so the test never touches the real policy tables or saved answers."""
    monkeypatch.setattr(kb, "embed_documents", fake_vectors)
    monkeypatch.setattr(llm_cache, "CACHE_DIR", tmp_path / "cache")
    conn = kb.connect()
    conn.execute("DROP SCHEMA IF EXISTS kb_test CASCADE")
    conn.execute("CREATE SCHEMA kb_test")
    conn.execute("SET search_path TO kb_test, public")
    yield conn
    conn.execute("DROP SCHEMA kb_test CASCADE")
    conn.close()


@needs_postgres
def test_reindex_touches_only_what_changed(test_schema, tmp_path):
    library = tmp_path / "policies"
    library.mkdir()
    for name in ("co-hotels.md", "co-faq.md"):
        (library / name).write_text((docs_parse.POLICY_DIR / name).read_text())
    prompts = []
    chat = fake_chat(prompts)
    first = kb.reindex(test_schema, library, chat=chat)
    assert (first["new"], first["unchanged"], first["chunks_total"]) == (2, 0, first["chunks_written"])
    second = kb.reindex(test_schema, library, chat=chat)
    assert (second["new"], second["changed"], second["unchanged"], second["chunks_written"]) == (0, 0, 2, 0)
    assert len(prompts) == first["chunks_written"]     # one context line per chunk, the first time only
    faq = library / "co-faq.md"
    faq.write_text(faq.read_text().replace("20 minutes", "30 minutes"))
    third = kb.reindex(test_schema, library, chat=chat)
    assert (third["changed"], third["unchanged"]) == (1, 1)
    (library / "co-hotels.md").unlink()
    fourth = kb.reindex(test_schema, library, chat=chat)
    assert fourth["deleted"] == 1
    left = test_schema.execute("SELECT DISTINCT doc_id FROM policy_chunks").fetchall()
    assert [row["doc_id"] for row in left] == ["co-faq"]

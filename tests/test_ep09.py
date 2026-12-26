"""ep09: the metrics by hand (checked against scikit-learn), RRF, filters, and BM25 in SQL against Python."""
import math

import pytest
from sklearn.metrics import ndcg_score

import docs_parse
import evals
import hybrid
import kb
from conftest import fake_chat, needs_postgres


def test_recall_and_reciprocal_rank():
    relevant = {"a": 2, "b": 1}
    ranked = ["x", "b", "y", "z", "q", "a"]
    assert evals.recall_at_k(ranked, relevant, 5) == 0.5     # b is in the top 5, a is 6th
    assert evals.reciprocal_rank(ranked, relevant) == 0.5    # first useful one at rank 2
    assert evals.reciprocal_rank(["x"], relevant) == 0.0


def test_ndcg_by_hand():
    relevant = {"a": 2, "b": 1}
    # ranked b, a: DCG = (2^1 - 1)/log2(2) + (2^2 - 1)/log2(3). Ideal a, b: 3/1 + 1/log2(3)
    expected = (1 + 3 / math.log2(3)) / (3 + 1 / math.log2(3))
    assert evals.ndcg_at_k(["b", "a"], relevant) == pytest.approx(expected)
    assert evals.ndcg_at_k(["a", "b"], relevant) == pytest.approx(1.0)


def test_ndcg_matches_scikit_learn_for_yes_no_relevance():
    """scikit-learn uses the grade itself as the gain, we use 2^grade - 1. With grades of 0 and 1 they agree."""
    ranked = ["x", "b", "y", "a", "z"]
    relevant = {"a": 1, "b": 1}
    truth = [[relevant.get(section, 0) for section in ranked]]
    scores = [[5, 4, 3, 2, 1]]          # our ranking, as scores
    assert evals.ndcg_at_k(ranked, relevant, 5) == pytest.approx(ndcg_score(truth, scores, k=5))


def test_rrf_rewards_being_high_in_both_lists():
    vector = [{"id": 1}, {"id": 2}, {"id": 3}]
    keyword = [{"id": 3}, {"id": 1}, {"id": 4}]
    fused = [chunk["id"] for chunk in hybrid.rrf(vector, keyword)]
    assert fused[:2] == [1, 3]
    assert fused[-1] in (2, 4)


def test_filters_from_the_question():
    assert hybrid.filters_for("Jugnu Air Lite fare?") == {"valid_on": "2027-02-02", "airline": "Jugnu Air"}
    assert "airline" not in hybrid.filters_for("Which airlines, Garuda or Sagar?")
    where, params = hybrid.where_clause({"airline": "Jugnu Air"})
    assert "d.airline IS NULL" in where     # company rules always pass the airline filter


def test_golden_filters_are_what_the_question_pins_down():
    for question in evals.load_golden()["questions"]:
        found = hybrid.filters_for(question["question"])
        assert found.get("airline") == question["filters"].get("airline"), question["id"]


@needs_postgres
def test_bm25_in_sql_matches_bm25_in_python(kb_schema, tmp_path):
    library = tmp_path / "policies"
    library.mkdir()
    for name in ("visa-thailand.md", "visa-singapore.md", "co-faq.md"):
        (library / name).write_text((docs_parse.POLICY_DIR / name).read_text())
    kb.reindex(kb_schema, library, chat=fake_chat([]))
    hits = hybrid.bm25_search(kb_schema, "Thailand digital arrival card")
    assert hits[0]["section_id"] == "visa-thailand#arrival-card"

    terms = kb_schema.execute("SELECT chunk_id, lexeme, tf FROM policy_terms").fetchall()
    lengths = {}
    for row in terms:
        lengths[row["chunk_id"]] = lengths.get(row["chunk_id"], 0) + row["tf"]
    n = len(lengths)
    average = sum(lengths.values()) / n
    query = kb_schema.execute("SELECT lexeme FROM unnest(to_tsvector('english', %s))",
                                ("Thailand digital arrival card",)).fetchall()
    score = 0.0
    for lexeme in {row["lexeme"] for row in query}:
        df = len([row for row in terms if row["lexeme"] == lexeme])
        tf = sum(row["tf"] for row in terms if row["lexeme"] == lexeme and row["chunk_id"] == hits[0]["id"])
        if df and tf:
            idf = math.log(1 + (n - df + 0.5) / (df + 0.5))
            score += idf * tf * (hybrid.K1 + 1) / (tf + hybrid.K1 * (1 - hybrid.B + hybrid.B *
                                                                     lengths[hits[0]["id"]] / average))
    assert hits[0]["score"] == pytest.approx(score)


@needs_postgres
def test_date_filter_drops_the_old_version(kb_schema, tmp_path):
    library = tmp_path / "policies"
    library.mkdir()
    for name in ("jg-refunds.md", "jg-refunds-2025.md"):
        (library / name).write_text((docs_parse.POLICY_DIR / name).read_text())
    kb.reindex(kb_schema, library, chat=fake_chat([]))
    found = hybrid.bm25_search(kb_schema, "Lite fare cancel", filters={"valid_on": "2027-02-02"})
    assert {hit["doc_id"] for hit in found} == {"jg-refunds"}
    found = hybrid.bm25_search(kb_schema, "Lite fare cancel", filters={"valid_on": "2026-01-15"})
    assert {hit["doc_id"] for hit in found} == {"jg-refunds-2025"}

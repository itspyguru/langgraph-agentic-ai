"""ep10: the cross-encoder by hand gives the same scores as CrossEncoder, and re-ranking re-orders."""
import types

import pytest

import rerank
from conftest import model_is_cached


def chunk(section_id, text, score):
    return {"id": section_id, "section_id": section_id, "title": "T", "heading": "H", "text": text, "score": score}


def test_rerank_sorts_by_the_cross_encoder_and_keeps_the_first_score(monkeypatch):
    fake = types.SimpleNamespace(predict=lambda pairs, batch_size=32: [len(passage) for question, passage in pairs])
    monkeypatch.setattr(rerank, "cross_encoder", lambda name=rerank.RERANKER: fake)
    chunks = [chunk("a", "short", 0.9), chunk("b", "a much longer passage", 0.5)]
    reranked = rerank.rerank("q", chunks)
    assert [c["section_id"] for c in reranked] == ["b", "a"]
    assert reranked[0]["first_score"] == 0.5
    assert rerank.rerank("q", []) == []


def test_search_and_rerank_times_both_stages(monkeypatch):
    fake = types.SimpleNamespace(predict=lambda pairs, batch_size=32: [1.0] * len(pairs))
    monkeypatch.setattr(rerank, "cross_encoder", lambda name=rerank.RERANKER: fake)
    asked = []

    def first_stage(conn, question, k):
        asked.append(k)
        return [chunk("a", "x", 0.1)]

    reranked, times = rerank.search_and_rerank(None, "q", first_stage, candidates=20)
    assert asked == [20]
    assert set(times) == {"search_ms", "rerank_ms"}


@pytest.mark.skipif(not model_is_cached(rerank.RERANKER), reason="the re-ranker is not downloaded")
def test_cross_encoder_by_hand_matches_sentence_transformers():
    question = "Can I change my Garuda Wings Saver ticket on the day of travel?"
    passages = ["Garuda Wings fare rules > Same-day change. Saver fares cannot make a same-day change.",
                "Jugnu Air baggage > Cabin bag. One cabin bag of up to 7 kg."]
    by_hand = rerank.scores_by_hand(question, passages)
    built_in = rerank.cross_encoder().predict([(question, passage) for passage in passages])
    assert by_hand == pytest.approx(list(built_in), abs=1e-4)
    assert by_hand[0] > by_hand[1]

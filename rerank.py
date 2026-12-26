"""ep10: the retrieval accuracy gap, and a cross-encoder to close it.

A bi-encoder (our gte-small) embeds the question and each chunk separately, then compares two vectors. It is
fast because the chunk vectors are computed once, at index time, but the question and the chunk never "see" each
other. A cross-encoder reads the question and one chunk together, in one pass, and outputs one relevance score.
Much better at judging, much too slow to run over the whole library. So: the fast search picks the candidates,
the cross-encoder re-orders them."""
import time
from functools import cache

import kb

RERANKER = "cross-encoder/ms-marco-MiniLM-L-6-v2"   # 22M parameters, trained on MS MARCO search logs
CANDIDATES = 50


def passage(chunk):
    """What the cross-encoder reads for a chunk: where it is from, then the text."""
    return f"{chunk['title']} > {chunk['heading']}. {chunk['text']}"


@cache
def tokenizer_and_model(name=RERANKER):
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    kb.quiet_transformers()
    tokenizer = AutoTokenizer.from_pretrained(name)
    model = AutoModelForSequenceClassification.from_pretrained(name)
    model.eval()
    return tokenizer, model


def scores_by_hand(question, passages, name=RERANKER):
    """The cross-encoder with plain transformers: question and passage go in as ONE input,
    "[CLS] question [SEP] passage [SEP]", and the classification head gives one number (a logit)."""
    import torch
    tokenizer, model = tokenizer_and_model(name)
    inputs = tokenizer([question] * len(passages), passages, padding=True, truncation=True,
                       max_length=512, return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits
    return logits[:, 0].tolist()


@cache
def cross_encoder(name=RERANKER):
    """The same thing, built in: sentence-transformers' CrossEncoder."""
    from sentence_transformers import CrossEncoder
    kb.quiet_transformers()
    return CrossEncoder(name, device="cpu")


def rerank(question, chunks, name=RERANKER):
    """Score every candidate against the question and sort by that score, best first."""
    if not chunks:
        return []
    pairs = []
    for chunk in chunks:
        pairs.append((question, passage(chunk)))
    scores = cross_encoder(name).predict(pairs, batch_size=32)
    reranked = []
    for chunk, score in zip(chunks, scores):
        reranked.append({**chunk, "first_score": chunk["score"], "score": float(score)})
    reranked.sort(key=lambda chunk: chunk["score"], reverse=True)
    return reranked


def search_and_rerank(conn, question, first_stage, candidates=CANDIDATES, name=RERANKER):
    """first_stage(conn, question, k) -> chunks. Returns the re-ranked chunks and the time each stage took."""
    start = time.perf_counter()
    chunks = first_stage(conn, question, candidates)
    middle = time.perf_counter()
    reranked = rerank(question, chunks, name)
    end = time.perf_counter()
    return reranked, {"search_ms": (middle - start) * 1000, "rerank_ms": (end - middle) * 1000}

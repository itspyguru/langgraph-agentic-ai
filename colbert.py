"""ep12, part 2: ColBERT late interaction, by hand and then with PyLate.

Our bi-encoder squeezes a whole chunk into ONE vector of 384 numbers. ColBERT keeps one small vector (128 numbers)
per token. To score a chunk, every token of the question finds its best-matching token in the chunk, and those
best matches are added up: MaxSim. "Jugnu" in the question must find "Jugnu" (or something close) in the chunk,
which one averaged vector can blur. It costs more storage (a vector per token) but is still precomputed, so it is
much faster than a cross-encoder. RAGatouille, which old tutorials use, stopped in May 2025, PyLate is maintained.
"""
from functools import cache
from pathlib import Path

import kb

MODEL = "lightonai/GTE-ModernColBERT-v1"    # 149M parameters, ModernBERT, 128 numbers per token
INDEX_DIR = Path(__file__).parent / "runtime" / "colbert"


@cache
def model():
    from pylate import models
    kb.quiet_transformers()
    return models.ColBERT(model_name_or_path=MODEL, device="cpu")


def load_chunks(conn):
    rows = conn.execute("""SELECT c.id, c.doc_id, d.title, c.section_id, c.heading, c.text
                           FROM policy_chunks c JOIN policy_docs d USING (doc_id)
                           ORDER BY c.id""")
    return rows.fetchall()


def passage(chunk):
    return f"{chunk['title']} > {chunk['heading']}. {chunk['text']}"


def encode_chunks(chunks):
    """One matrix per chunk: a row of 128 numbers for every token."""
    texts = [passage(chunk) for chunk in chunks]
    return model().encode(texts, is_query=False, batch_size=32, show_progress_bar=False)


def encode_question(question):
    return model().encode([question], is_query=True, show_progress_bar=False)[0]


def maxsim(question_tokens, chunk_tokens):
    """For each question token, its best dot product with any chunk token. Then add them up."""
    similarities = question_tokens @ chunk_tokens.T        # (question tokens) x (chunk tokens)
    return float(similarities.max(axis=1).sum())


def search_by_hand(question, chunks, chunk_embeddings, k=50):
    """Score every chunk with MaxSim. Fine for 179 chunks, too slow for millions: that is what PLAID is for."""
    question_tokens = encode_question(question)
    scored = []
    for chunk, tokens in zip(chunks, chunk_embeddings):
        scored.append({**chunk, "score": maxsim(question_tokens, tokens)})
    scored.sort(key=lambda chunk: chunk["score"], reverse=True)
    return scored[:k]


def build_index(chunks, chunk_embeddings):
    """PyLate's PLAID index: token vectors grouped around centroids and compressed, so a search only scores
    the chunks whose tokens sit near the question's tokens."""
    from pylate import indexes
    index = indexes.PLAID(index_folder=str(INDEX_DIR), index_name="policies", override=True, show_progress=False)
    index.add_documents(documents_ids=[str(chunk["id"]) for chunk in chunks],
                        documents_embeddings=chunk_embeddings)
    return index


def search_index(index, question, chunks_by_id, k=50):
    from pylate import retrieve
    retriever = retrieve.ColBERT(index=index)
    results = retriever.retrieve(queries_embeddings=[encode_question(question)], k=k)[0]
    found = []
    for result in results:
        found.append({**chunks_by_id[int(result["id"])], "score": float(result["score"])})
    return found


def keep(chunks, conn, filters):
    """ColBERT's index has no WHERE clause: filter afterwards, with the same rules as hybrid.py."""
    import hybrid
    if not filters:
        return chunks
    where, params = hybrid.where_clause(filters)
    allowed = conn.execute(f"SELECT doc_id FROM policy_docs d WHERE {where}", params).fetchall()
    allowed = {row["doc_id"] for row in allowed}
    return [chunk for chunk in chunks if chunk["doc_id"] in allowed]

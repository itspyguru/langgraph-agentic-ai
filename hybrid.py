"""ep09: hybrid search inside Postgres. Keyword search (BM25, written by hand in SQL) + vector search, fused with
reciprocal rank fusion (RRF), with metadata filters on airline and on the date a document is valid.

Course 1 did hybrid search in OpenSearch, which has BM25 built in. Postgres full-text search does not: ts_rank
counts how often the words appear, but it has no IDF, so "fare" (in 40 chunks) weighs as much as "TDAC" (in 1).
So we compute BM25 ourselves from the tsvector column."""
import kb
import tools

K1 = 1.2     # BM25: how fast repeating a word stops adding score
B = 0.75     # BM25: how much a long chunk is penalised
RRF_K = 60   # RRF: rank r scores 1 / (60 + r)


AIRLINES = {"garuda": "Garuda Wings", "jugnu": "Jugnu Air", "sagar": "Sagar Airways"}


def filters_for(question, valid_on=None):
    """The filters a question pins down by itself. An airline only if exactly one is named. A date always:
    YatraDesk's today, so the 2025 versions of the baggage and refund rules drop out."""
    filters = {"valid_on": valid_on or tools.now().date().isoformat()}
    named = []
    for word, airline in AIRLINES.items():
        if word in question.lower():
            named.append(airline)
    if len(named) == 1:
        filters["airline"] = named[0]
    return filters


def where_clause(filters):
    """SQL for the filters, on policy_docs d. Company rules have no airline, so they always pass the airline
    filter: "Jugnu Air" means Jugnu's documents plus the company's."""
    clauses = ["TRUE"]
    params = {}
    if filters and filters.get("airline"):
        clauses.append("(d.airline = %(airline)s OR d.airline IS NULL)")
        params["airline"] = filters["airline"]
    if filters and filters.get("topic"):
        clauses.append("d.topic = %(topic)s")
        params["topic"] = filters["topic"]
    if filters and filters.get("valid_on"):
        clauses.append("d.valid_from <= %(valid_on)s AND (d.valid_to IS NULL OR d.valid_to >= %(valid_on)s)")
        params["valid_on"] = filters["valid_on"]
    return " AND ".join(clauses), params


def vector_search(conn, query, k=50, filters=None, column="embedding", vector=None):
    """vector: search with this embedding instead of the question's (ep11's HyDE passes a made-up answer's)."""
    if vector is None:
        vector = kb.embed_query(query)
    where, params = where_clause(filters)
    params.update({"query": vector, "k": k})
    rows = conn.execute(
        f"""SELECT c.id, c.doc_id, d.title, c.section_id, c.heading, c.text,
                   1 - (c.{column} <=> %(query)s) AS score
            FROM policy_chunks c JOIN policy_docs d USING (doc_id)
            WHERE {where}
            ORDER BY c.{column} <=> %(query)s
            LIMIT %(k)s""",
        params,
    )
    return rows.fetchall()


def fts_search(conn, query, k=50, filters=None, match="any"):
    """Postgres's own full-text search, ranked by ts_rank_cd. match="all" is websearch_to_tsquery, which needs
    every word of the question in the chunk. match="any" ORs the words together."""
    where, params = where_clause(filters)
    params.update({"query": query, "k": k})
    if match == "all":
        tsquery = "websearch_to_tsquery('english', %(query)s)"
    else:
        tsquery = "replace(plainto_tsquery('english', %(query)s)::text, '&', '|')::tsquery"
    rows = conn.execute(
        f"""SELECT c.id, c.doc_id, d.title, c.section_id, c.heading, c.text,
                   ts_rank_cd(c.tsv, {tsquery}) AS score
            FROM policy_chunks c JOIN policy_docs d USING (doc_id)
            WHERE c.tsv @@ {tsquery} AND {where}
            ORDER BY score DESC
            LIMIT %(k)s""",
        params,
    )
    return rows.fetchall()


BM25_SQL = """
WITH query_terms AS (
    SELECT DISTINCT lexeme FROM unnest(to_tsvector('english', %(query)s))
),
corpus AS (
    SELECT count(DISTINCT chunk_id) AS n, sum(tf)::float / count(DISTINCT chunk_id) AS avg_length
    FROM policy_terms
),
lengths AS (
    SELECT chunk_id, sum(tf) AS length FROM policy_terms GROUP BY chunk_id
),
document_frequency AS (
    SELECT lexeme, count(*) AS df FROM policy_terms
    WHERE lexeme IN (SELECT lexeme FROM query_terms)
    GROUP BY lexeme
),
scores AS (
    SELECT t.chunk_id,
           sum(ln(1 + (corpus.n - f.df + 0.5) / (f.df + 0.5))                       -- IDF: rare words count more
               * t.tf * (%(k1)s + 1)
               / (t.tf + %(k1)s * (1 - %(b)s + %(b)s * l.length / corpus.avg_length))  -- TF, saturated
              ) AS score
    FROM policy_terms t
    JOIN document_frequency f USING (lexeme)
    JOIN lengths l USING (chunk_id)
    CROSS JOIN corpus
    GROUP BY t.chunk_id
)
SELECT c.id, c.doc_id, d.title, c.section_id, c.heading, c.text, s.score
FROM scores s
JOIN policy_chunks c ON c.id = s.chunk_id
JOIN policy_docs d USING (doc_id)
WHERE {where}
ORDER BY s.score DESC
LIMIT %(k)s
"""


def bm25_search(conn, query, k=50, filters=None):
    where, params = where_clause(filters)
    params.update({"query": query, "k": k, "k1": K1, "b": B})
    return conn.execute(BM25_SQL.format(where=where), params).fetchall()


def rrf(*ranked_lists, k=RRF_K):
    """Reciprocal rank fusion: a chunk's score is the sum of 1 / (k + rank) over every list it is in.
    Only the ranks matter, so a cosine of 0.9 and a BM25 of 14.2 never have to be compared."""
    scores = {}
    chunks = {}
    for ranked in ranked_lists:
        for rank, chunk in enumerate(ranked, start=1):
            scores[chunk["id"]] = scores.get(chunk["id"], 0) + 1 / (k + rank)
            chunks[chunk["id"]] = chunk
    fused = []
    for chunk_id in sorted(scores, key=scores.get, reverse=True):
        fused.append({**chunks[chunk_id], "score": scores[chunk_id]})
    return fused


def hybrid_search(conn, query, k=50, filters=None):
    return rrf(vector_search(conn, query, k, filters), bm25_search(conn, query, k, filters))


def retrieve(conn, question, k=10, filters="auto"):
    """The policy desk's search from ep09 on: hybrid, with the filters the question pins down."""
    if filters == "auto":
        filters = filters_for(question)
    return kb.top_sections(hybrid_search(conn, question, 50, filters), k)

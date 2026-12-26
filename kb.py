"""ep08: YatraDesk's policy knowledge base in Postgres with pgvector.

Course 1 kept its chunks in OpenSearch. Here they go in the same Postgres that already holds the agent's
checkpoints, store and bookings: one database, one container, and SQL joins between policies and bookings.

    policy_docs     one row per file: metadata, the content hash, the whole text (the parent)
    policy_chunks   one row per child chunk: its text, its context line, and its embedding (HNSW index)"""
import hashlib
import time
from functools import cache

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

import docs_parse
import llm_cache
from memory import DB_URL

# gte-small: 33M parameters, 384 numbers per text, runs on a CPU. On our golden set (ep09) it beat
# all-MiniLM-L6-v2, bge-small-en-v1.5 and e5-small-v2 with every kind of chunk text (docs/milestone2-results.md).
EMBED_MODEL = "thenlper/gte-small"
DIMENSIONS = 384
PIPELINE = f"{EMBED_MODEL}|{docs_parse.CHILD_WORDS} words|context v1"      # change it and everything re-indexes

SCHEMA = f"""
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS policy_docs (
    doc_id      text PRIMARY KEY,
    path        text NOT NULL,
    title       text NOT NULL,
    airline     text,
    topic       text,
    country     text,
    valid_from  date,
    valid_to    date,
    body        text NOT NULL,
    content_hash text NOT NULL,
    indexed_at  timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS policy_chunks (
    id          bigserial PRIMARY KEY,
    doc_id      text NOT NULL REFERENCES policy_docs ON DELETE CASCADE,
    section_id  text NOT NULL,
    heading     text NOT NULL,
    text        text NOT NULL,
    context     text NOT NULL,
    embedding   vector({DIMENSIONS}) NOT NULL,          -- "title > heading" + the chunk
    embedding_context vector({DIMENSIONS}) NOT NULL,  -- the model's context line + the chunk
    embedding_plain vector({DIMENSIONS}) NOT NULL     -- the chunk alone
);
CREATE INDEX IF NOT EXISTS policy_chunks_hnsw ON policy_chunks USING hnsw (embedding vector_cosine_ops);

-- ep09: the words of every chunk for keyword search, and one row per (chunk, word) for BM25 (hybrid.py)
ALTER TABLE policy_chunks ADD COLUMN IF NOT EXISTS tsv tsvector
    GENERATED ALWAYS AS (to_tsvector('english', heading || ' ' || context || ' ' || text)) STORED;
CREATE INDEX IF NOT EXISTS policy_chunks_tsv ON policy_chunks USING gin (tsv);
CREATE MATERIALIZED VIEW IF NOT EXISTS policy_terms AS
    SELECT c.id AS chunk_id, t.lexeme, cardinality(t.positions) AS tf
    FROM policy_chunks c, unnest(c.tsv) AS t;
CREATE INDEX IF NOT EXISTS policy_terms_lexeme ON policy_terms (lexeme);
"""

CONTEXT_PROMPT = """<document>
{document}
</document>
Here is the chunk we want to situate within the whole document
<chunk>
{chunk}
</chunk>
Please give a short succinct context to situate this chunk within the overall document for the purposes of \
improving search retrieval of the chunk. Answer only with the succinct context and nothing else."""


def connect():
    conn = psycopg.connect(DB_URL, autocommit=True, row_factory=dict_row)
    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
    register_vector(conn)    # numpy arrays <-> the vector type
    return conn


def setup(conn):
    conn.execute(SCHEMA)


def quiet_transformers():
    """transformers 5 prints a load report and progress bars for every model. Keep the terminal readable."""
    import transformers
    transformers.logging.set_verbosity_error()
    transformers.logging.disable_progress_bar()


@cache
def embedder():
    from sentence_transformers import SentenceTransformer
    quiet_transformers()
    return SentenceTransformer(EMBED_MODEL, device="cpu")


def embed_documents(texts):
    return embedder().encode(texts, normalize_embeddings=True, batch_size=32)


def embed_query(text):
    return embedder().encode(text, normalize_embeddings=True)


def content_hash(path):
    """The file's bytes plus how we index it. Same hash = nothing to do."""
    digest = hashlib.sha256(PIPELINE.encode())
    with open(path, "rb") as file:
        digest.update(file.read())
    return digest.hexdigest()


def chunk_context(document, chunk, spend, chat=None):
    """Contextual retrieval: one line from the model that says where this chunk sits in its document.
    "Garuda Wings refunds: the Flexi fare" is the part a lone chunk like "costs ₹1,500" is missing."""
    prompt = CONTEXT_PROMPT.format(document=document.body, chunk=chunk)
    return llm_cache.ask("context", prompt, spend, chat)


def index_document(conn, document, digest, spend, chat=None, contextual=True):
    """Replace one document: delete its old row (its chunks go with it, ON DELETE CASCADE), insert the new."""
    meta = document.meta
    conn.execute("DELETE FROM policy_docs WHERE doc_id = %s", (document.doc_id,))
    conn.execute(
        """INSERT INTO policy_docs (doc_id, path, title, airline, topic, country, valid_from, valid_to,
                                    body, content_hash)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (document.doc_id, document.path, meta["title"], meta.get("airline"), meta.get("topic"),
         meta.get("country"), meta.get("valid_from"), meta.get("valid_to") or None, document.body, digest),
    )
    rows = []
    for section in document.sections:
        for chunk in docs_parse.child_chunks(section):
            context = ""
            if contextual:
                context = chunk_context(document, chunk, spend, chat)
            rows.append((section, chunk, context))
    # Three versions of every chunk, so ep09 can measure which one finds the right section.
    # The free one: the document title and the section heading in front of the chunk.
    with_title = embed_documents([f"{meta['title']} > {section.heading}\n{chunk}" for section, chunk, context in rows])
    with_context = embed_documents([context + "\n" + chunk for section, chunk, context in rows])
    plain = embed_documents([chunk for section, chunk, context in rows])
    values = []
    for i, (section, chunk, context) in enumerate(rows):
        values.append((document.doc_id, section.section_id, section.heading, chunk, context,
                       with_title[i], with_context[i], plain[i]))
    with conn.cursor() as cursor:
        cursor.executemany(
            """INSERT INTO policy_chunks (doc_id, section_id, heading, text, context,
                                          embedding, embedding_context, embedding_plain)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            values,
        )
    return len(rows)


def reindex(conn, folder=docs_parse.POLICY_DIR, chat=None, contextual=True):
    """Index only what changed since the last run, by content hash. Returns counts, never just "ok":
    a re-index that silently does nothing looks exactly like one that worked."""
    setup(conn)
    start = time.perf_counter()
    spend = llm_cache.Spend()
    known = {}
    for row in conn.execute("SELECT doc_id, content_hash FROM policy_docs"):
        known[row["doc_id"]] = row["content_hash"]
    counts = {"new": 0, "changed": 0, "unchanged": 0, "deleted": 0, "chunks_written": 0}
    seen = set()
    for document in docs_parse.load_documents(folder):
        seen.add(document.doc_id)
        digest = content_hash(document.path)
        if known.get(document.doc_id) == digest:
            counts["unchanged"] += 1
            continue
        if document.doc_id in known:
            counts["changed"] += 1
        else:
            counts["new"] += 1
        counts["chunks_written"] += index_document(conn, document, digest, spend, chat, contextual)
    for doc_id in set(known) - seen:
        conn.execute("DELETE FROM policy_docs WHERE doc_id = %s", (doc_id,))
        counts["deleted"] += 1
    if counts["new"] or counts["changed"] or counts["deleted"]:
        conn.execute("REFRESH MATERIALIZED VIEW policy_terms")   # BM25's word table is a snapshot (ep09)
    counts["chunks_total"] = conn.execute("SELECT count(*) AS n FROM policy_chunks").fetchone()["n"]
    counts["seconds"] = round(time.perf_counter() - start, 1)
    counts["spend"] = spend
    return counts


def vector_search(conn, query, k=10, column="embedding"):
    """The k chunks whose embedding is closest to the question's (cosine distance, <=>)."""
    question = embed_query(query)
    rows = conn.execute(
        f"""SELECT c.id, c.doc_id, c.section_id, c.heading, c.text, c.context,
                   1 - (c.{column} <=> %s) AS score
            FROM policy_chunks c
            ORDER BY c.{column} <=> %s
            LIMIT %s""",
        (question, question, k),
    )
    return rows.fetchall()


def top_sections(hits, k=10):
    """Many chunks can come from one section. Keep each section once, at its best chunk's rank."""
    sections = []
    seen = set()
    for hit in hits:
        if hit["section_id"] not in seen:
            seen.add(hit["section_id"])
            sections.append(hit)
    return sections[:k]


def section_texts(conn, section_ids):
    """Whole sections, by id, in the order asked for."""
    rows = conn.execute(
        """SELECT section_id, heading, string_agg(text, ' ' ORDER BY id) AS text
           FROM policy_chunks WHERE section_id = ANY(%s)
           GROUP BY section_id, heading""",
        (list(section_ids),),
    )
    by_id = {}
    for row in rows:
        by_id[row["section_id"]] = row
    return [by_id[section_id] for section_id in section_ids if section_id in by_id]


def parents(conn, doc_ids):
    """The whole documents the chunks came from, section by section: what we send to the model.
    A section's chunks never overlap, so joining them in order gives the section back."""
    rows = conn.execute(
        """SELECT d.doc_id, d.title, c.section_id, c.heading, string_agg(c.text, ' ' ORDER BY c.id) AS text
           FROM policy_docs d JOIN policy_chunks c USING (doc_id)
           WHERE d.doc_id = ANY(%s)
           GROUP BY d.doc_id, d.title, c.section_id, c.heading
           ORDER BY min(c.id)""",
        (list(doc_ids),),
    )
    documents = {}
    for row in rows:
        documents.setdefault(row["doc_id"], {"doc_id": row["doc_id"], "title": row["title"], "sections": []})
        documents[row["doc_id"]]["sections"].append(row)
    return [documents[doc_id] for doc_id in doc_ids if doc_id in documents]

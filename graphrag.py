"""ep12, part 1: GraphRAG. The model reads every section once and writes down the things in it (airlines, fares,
loyalty tiers, benefits, forms, countries) and how they relate ("Sagar Miles Sapphire" -includes-> "lounge
access"). The graph lives in three Postgres tables, no graph database. To answer, we find the question's
entities, walk the graph from them, and return the sections where the walk lands.

That is good at questions whose answer is spread over documents that share an entity ("which airlines give
lounge access...") and weak at everything a single good chunk answers. ep12's table shows both."""
import json
import re

import kb
import llm_cache

HOPS = 1
SEEDS = 6

SCHEMA = """
CREATE TABLE IF NOT EXISTS graph_entities (
    id        serial PRIMARY KEY,
    name      text UNIQUE NOT NULL,
    type      text NOT NULL,
    embedding vector(384) NOT NULL
);
CREATE TABLE IF NOT EXISTS graph_relations (
    source     int NOT NULL REFERENCES graph_entities ON DELETE CASCADE,
    relation   text NOT NULL,
    target     int NOT NULL REFERENCES graph_entities ON DELETE CASCADE,
    section_id text NOT NULL
);
CREATE TABLE IF NOT EXISTS graph_mentions (
    entity     int NOT NULL REFERENCES graph_entities ON DELETE CASCADE,
    section_id text NOT NULL,
    PRIMARY KEY (entity, section_id)
);
"""

EXTRACT_PROMPT = """Extract a small knowledge graph from one section of a company's travel policy library.

Document: {title}
Section: {heading}
Text: {text}

Answer with JSON only, in this shape:
{{"entities": [{{"name": "...", "type": "..."}}], "relations": [{{"source": "...", "relation": "...", "target": "..."}}]}}

Entity types: airline, fare, loyalty_tier, benefit, fee, rule, form, country, visa, document, place, other.
Use full, specific names that make sense on their own: "Garuda Wings Saver fare", not "Saver". "Sagar Miles \
Sapphire", not "Sapphire". General things get general names: "lounge access", "checked baggage", "free change".
Relations are short snake_case verbs: offers, includes, does_not_include, costs, requires, allows, forbids, \
applies_to. Every relation's source and target must be in the entities list. At most 12 entities and 12 \
relations: the ones a traveller would ask about."""


def setup(conn):
    conn.execute(SCHEMA)


def normalise(name):
    return re.sub(r"\s+", " ", name.strip().lower())


def parse_graph(text):
    """The model's JSON, even if it wrapped it in a ```json fence."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1].rsplit("```", 1)[0]
    try:
        graph = json.loads(text)
    except json.JSONDecodeError:
        return {"entities": [], "relations": []}
    return {"entities": graph.get("entities", []), "relations": graph.get("relations", [])}


def sections(conn):
    rows = conn.execute("""SELECT d.title, c.section_id, c.heading, string_agg(c.text, ' ' ORDER BY c.id) AS text
                           FROM policy_chunks c JOIN policy_docs d USING (doc_id)
                           GROUP BY d.title, c.section_id, c.heading
                           ORDER BY min(c.id)""")
    return rows.fetchall()


def extract(section, spend=None, chat=None):
    prompt = EXTRACT_PROMPT.format(title=section["title"], heading=section["heading"], text=section["text"])
    return parse_graph(llm_cache.ask("graph", prompt, spend, chat, reasoning=False))


def build(conn, spend=None, chat=None):
    """Rebuild the whole graph from the sections. Extraction answers are cached, so a rebuild costs $0."""
    setup(conn)
    conn.execute("TRUNCATE graph_relations, graph_mentions, graph_entities")
    names = {}          # normalised name -> (type, set of section ids)
    relations = []
    for section in sections(conn):
        graph = extract(section, spend, chat)
        for entity in graph["entities"]:
            if not isinstance(entity, dict) or not entity.get("name"):
                continue
            name = normalise(entity["name"])
            names.setdefault(name, (entity.get("type", "other"), set()))
            names[name][1].add(section["section_id"])
        for relation in graph["relations"]:
            source = normalise(str(relation.get("source", "")))
            target = normalise(str(relation.get("target", "")))
            if source in names and target in names and source != target:
                relations.append((source, relation.get("relation", "related_to"), target, section["section_id"]))
    ordered = sorted(names)
    vectors = kb.embed_documents(ordered)
    ids = {}
    for name, vector in zip(ordered, vectors):
        entity_type, mentioned_in = names[name]
        row = conn.execute("INSERT INTO graph_entities (name, type, embedding) VALUES (%s, %s, %s) RETURNING id",
                           (name, entity_type, vector)).fetchone()
        ids[name] = row["id"]
        for section_id in mentioned_in:
            conn.execute("INSERT INTO graph_mentions VALUES (%s, %s)", (ids[name], section_id))
    with conn.cursor() as cursor:
        cursor.executemany("INSERT INTO graph_relations VALUES (%s, %s, %s, %s)",
                           [(ids[source], relation, ids[target], section_id)
                            for source, relation, target, section_id in relations])
    return {"entities": len(names), "relations": len(relations), "sections": len(sections(conn))}


def seed_entities(conn, question, k=SEEDS):
    """The question's entities: the k entity names closest to the question, plus any named in it word for word."""
    rows = conn.execute("""SELECT id, name FROM graph_entities ORDER BY embedding <=> %s LIMIT %s""",
                        (kb.embed_query(question), k)).fetchall()
    seeds = {row["id"]: row["name"] for row in rows}
    text = normalise(question)
    for row in conn.execute("SELECT id, name FROM graph_entities WHERE length(name) > 3").fetchall():
        if re.search(r"\b" + re.escape(row["name"]) + r"\b", text):
            seeds[row["id"]] = row["name"]
    return seeds


WALK_SQL = """
WITH RECURSIVE walk(entity, hop) AS (
    SELECT unnest(%(seeds)s::int[]), 0
    UNION
    SELECT CASE WHEN r.source = w.entity THEN r.target ELSE r.source END, w.hop + 1
    FROM walk w
    JOIN graph_relations r ON w.entity IN (r.source, r.target)
    WHERE w.hop < %(hops)s
),
reached AS (
    SELECT entity, min(hop) AS hop FROM walk GROUP BY entity
),
degree AS (
    SELECT entity, count(*) AS sections FROM graph_mentions GROUP BY entity
)
SELECT m.section_id, split_part(m.section_id, '#', 1) AS doc_id,
       sum(1.0 / (1 + r.hop) / ln(2 + d.sections)) AS score
FROM reached r
JOIN graph_mentions m USING (entity)
JOIN degree d USING (entity)
GROUP BY m.section_id
ORDER BY score DESC
LIMIT %(k)s
"""


def graph_search(conn, question, k=50, hops=HOPS):
    """Walk out from the seeds. A section scores for every entity the walk reaches in it: more for entities close
    to the question (1 / (1 + hops)), less for entities that are everywhere (1 / ln(2 + sections it is in))."""
    seeds = seed_entities(conn, question)
    rows = conn.execute(WALK_SQL, {"seeds": list(seeds), "hops": hops, "k": k}).fetchall()
    found = []
    for row in rows:
        found.append({"id": row["section_id"], "section_id": row["section_id"], "doc_id": row["doc_id"],
                      "score": float(row["score"])})
    return found


def neighbours(conn, name):
    """Everything one step away from an entity, for showing the graph on screen."""
    rows = conn.execute("""SELECT s.name AS source, r.relation, t.name AS target, r.section_id
                           FROM graph_relations r
                           JOIN graph_entities s ON s.id = r.source
                           JOIN graph_entities t ON t.id = r.target
                           WHERE s.name = %(name)s OR t.name = %(name)s
                           ORDER BY r.section_id""", {"name": normalise(name)})
    return rows.fetchall()


def entity_count_by_degree(conn, limit=10):
    rows = conn.execute("""SELECT e.name, count(*) AS sections FROM graph_mentions m JOIN graph_entities e
                           ON e.id = m.entity GROUP BY e.name ORDER BY sections DESC LIMIT %s""", (limit,))
    return rows.fetchall()

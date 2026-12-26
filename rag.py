"""ep08: answer a policy question from the knowledge base, with citations we check.

retrieve small chunks -> keep the best sections -> send their whole documents (the parents) -> the model answers
and cites section ids like [gw-refunds#no-show] -> we check every citation is a section we really sent."""
import re

import hybrid
import kb
import llm

CITATION = re.compile(r"\[([a-z0-9-]+#[a-z0-9-]+)\]")
MAX_PARENTS = 3

ANSWER_PROMPT = """You are YatraDesk's policy desk. Answer the traveller's question using only the sources below.
After every fact, cite the section it came from in square brackets, like [co-travel-policy#p-01-fare-cap-per-grade].
If the sources do not answer the question, say so. Answer in at most four sentences.

{sources}

Question: {question}"""


def retrieve(conn, question, k=10):
    """The search the policy desk uses. ep08: vector search over the child chunks. ep09: hybrid + filters.
    ep11: hybrid + filters, then the top 20 re-ranked by the cross-encoder (its score grades the evidence)."""
    import rerank
    found = hybrid.hybrid_search(conn, question, 20, hybrid.filters_for(question))
    return kb.top_sections(rerank.rerank(question, found), k)


def format_sources(documents):
    parts = []
    for document in documents:
        lines = [f"<document title={document['title']!r}>"]
        for section in document["sections"]:
            lines.append(f"[{section['section_id']}] {section['heading']}: {section['text']}")
        lines.append("</document>")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def check_citations(text, documents):
    """Split the answer's citations into ones we sent and ones the model made up."""
    sent = set()
    for document in documents:
        for section in document["sections"]:
            sent.add(section["section_id"])
    cited = CITATION.findall(text)
    good = [section_id for section_id in cited if section_id in sent]
    bad = [section_id for section_id in cited if section_id not in sent]
    return good, bad


def answer(conn, question, search=None, chat=None):
    """Returns the answer, the sections we found, the parents we sent, and the citation check."""
    if search is None:
        search = retrieve
    if chat is None:
        chat = llm.chat
    sections = search(conn, question)
    doc_ids = []
    for section in sections:
        if section["doc_id"] not in doc_ids and len(doc_ids) < MAX_PARENTS:
            doc_ids.append(section["doc_id"])
    documents = kb.parents(conn, doc_ids)
    prompt = ANSWER_PROMPT.format(sources=format_sources(documents), question=question)
    message, stats = chat([{"role": "user", "content": prompt}])
    good, bad = check_citations(message.content, documents)
    return {
        "answer": message.content,
        "sections": [section["section_id"] for section in sections],
        "parents": doc_ids,
        "cited": good,
        "made_up_citations": bad,
        "stats": stats,
    }


def search_policies_tool(search=None):
    """The policy desk agent's tool (ep07's agent used to read five fixed rules, now it searches the library)."""
    from langchain.tools import tool

    if search is None:
        search = retrieve

    @tool
    def search_policies(query: str) -> dict:
        """Search the travel policy library: company rules, airline baggage, refund and fare rules, loyalty
        programmes, delays and visa notes. Returns the best sections with their ids. Cite the ids."""
        with kb.connect() as conn:
            hits = search(conn, query)[:5]
            sections = kb.section_texts(conn, [hit["section_id"] for hit in hits])
        found = []
        for section in sections:
            found.append({"section_id": section["section_id"], "heading": section["heading"],
                          "text": section["text"]})
        # a dict, not a bare list: an empty list reaches the model as an empty message (ep03)
        return {"query": query, "count": len(found), "sections": found}

    return search_policies

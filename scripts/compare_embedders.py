"""ep09: which small embedding model should YatraDesk use? Four CPU models, three versions of the chunk text,
the same golden set. Exact search in numpy (no index), so only the model and the text differ.

    python scripts/compare_embedders.py      (needs `python cli.py ep08 index` first: it reads the chunks)"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import evals  # noqa: E402  (needs the path above)
import kb  # noqa: E402

MODELS = {                      # name: (query prefix, document prefix) each model was trained with
    "sentence-transformers/all-MiniLM-L6-v2": ("", ""),
    "BAAI/bge-small-en-v1.5": ("Represent this sentence for searching relevant passages: ", ""),
    "intfloat/e5-small-v2": ("query: ", "passage: "),
    "thenlper/gte-small": ("", ""),
}


def chunk_texts(rows, version):
    texts = []
    for row in rows:
        if version == "chunk only":
            texts.append(row["text"])
        elif version == "title > heading":
            texts.append(f"{row['title']} > {row['heading']}\n{row['text']}")
        else:
            texts.append(row["context"] + "\n" + row["text"])
    return texts


def main():
    from sentence_transformers import SentenceTransformer
    kb.quiet_transformers()
    conn = kb.connect()
    rows = conn.execute("""SELECT c.section_id, c.heading, c.text, c.context, d.title
                           FROM policy_chunks c JOIN policy_docs d USING (doc_id) ORDER BY c.id""").fetchall()
    golden = evals.load_golden()["questions"]
    results = []
    for name, (query_prefix, document_prefix) in MODELS.items():
        model = SentenceTransformer(name, device="cpu")
        for version in ("chunk only", "model's context line", "title > heading"):
            texts = [document_prefix + text for text in chunk_texts(rows, version)]
            matrix = model.encode(texts, normalize_embeddings=True)

            def search(question, model=model, matrix=matrix, query_prefix=query_prefix):
                vector = model.encode(query_prefix + question["question"], normalize_embeddings=True)
                ranked = []
                for i in np.argsort(-(matrix @ vector)):
                    if rows[i]["section_id"] not in ranked:
                        ranked.append(rows[i]["section_id"])
                return ranked

            results.append(evals.evaluate(search, golden, f"{name.split('/')[1]}, {version}"))
    evals.print_table(results)


if __name__ == "__main__":
    main()

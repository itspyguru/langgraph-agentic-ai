"""ep09: how good is our retrieval? Three numbers, written by hand, over a golden set we wrote by hand.

    recall@5   of the sections that answer the question, how many are in the top 5?
    MRR        1 / the rank of the first useful section, averaged (1.0 = always first)
    nDCG@10    the top 10 scored by usefulness and position: a grade-2 section at rank 1 counts most

Every search method returns a ranked list of section ids, so all of them (ep09-ep12) go through the same
evaluate() and print in the same table."""
import json
import math
import statistics
import time
from pathlib import Path

GOLDEN = Path(__file__).parent / "data" / "golden.json"


def load_golden():
    return json.loads(GOLDEN.read_text())


def recall_at_k(ranked, relevant, k=5):
    found = 0
    for section_id in ranked[:k]:
        if relevant.get(section_id, 0) > 0:
            found += 1
    return found / len(relevant)


def reciprocal_rank(ranked, relevant):
    for rank, section_id in enumerate(ranked, start=1):
        if relevant.get(section_id, 0) > 0:
            return 1 / rank
    return 0.0


def dcg(grades):
    total = 0.0
    for rank, grade in enumerate(grades, start=1):
        total += (2 ** grade - 1) / math.log2(rank + 1)
    return total


def ndcg_at_k(ranked, relevant, k=10):
    """DCG of our top k, divided by the DCG of the best possible top k."""
    grades = []
    for section_id in ranked[:k]:
        grades.append(relevant.get(section_id, 0))
    ideal = sorted(relevant.values(), reverse=True)[:k]
    return dcg(grades) / dcg(ideal)


def evaluate(search, questions, name=""):
    """search(question) -> ranked section ids. Returns the averages, the averages per kind, and every row."""
    rows = []
    for question in questions:
        start = time.perf_counter()
        ranked = search(question)
        milliseconds = (time.perf_counter() - start) * 1000
        rows.append({
            "id": question["id"],
            "kind": question["kind"],
            "recall@5": recall_at_k(ranked, question["relevant"], 5),
            "mrr": reciprocal_rank(ranked, question["relevant"]),
            "ndcg@10": ndcg_at_k(ranked, question["relevant"], 10),
            "ms": milliseconds,
            "ranked": ranked[:10],
        })
    return {"name": name, "all": averages(rows), "by_kind": by_kind(rows), "rows": rows}


def averages(rows):
    return {
        "recall@5": statistics.mean(row["recall@5"] for row in rows),
        "mrr": statistics.mean(row["mrr"] for row in rows),
        "ndcg@10": statistics.mean(row["ndcg@10"] for row in rows),
        "ms_p50": statistics.median(row["ms"] for row in rows),
        "ms_p95": percentile([row["ms"] for row in rows], 95),
        "n": len(rows),
    }


def percentile(values, p):
    """The value p% of the way up the sorted list (nearest rank)."""
    ordered = sorted(values)
    index = max(0, math.ceil(p / 100 * len(ordered)) - 1)
    return ordered[index]


def by_kind(rows):
    kinds = {}
    for row in rows:
        kinds.setdefault(row["kind"], []).append(row)
    result = {}
    for kind, kind_rows in sorted(kinds.items()):
        result[kind] = averages(kind_rows)
    return result


def print_table(results):
    print(f"\n| {'method':<40} | recall@5 | MRR   | nDCG@10 | ms p50 | ms p95 |")
    print(f"|{'-' * 42}|----------|-------|---------|--------|--------|")
    for result in results:
        scores = result["all"]
        print(f"| {result['name']:<40} | {scores['recall@5']:.3f}    | {scores['mrr']:.3f} | {scores['ndcg@10']:.3f}"
              f"   | {scores['ms_p50']:6.1f} | {scores['ms_p95']:6.1f} |")


def print_kinds(results, metric="ndcg@10"):
    kinds = list(results[0]["by_kind"])
    header = " | ".join(f"{kind:<10}" for kind in kinds)
    print(f"\n{metric} by kind of question")
    print(f"| {'method':<40} | {header} |")
    for result in results:
        cells = " | ".join(f"{result['by_kind'][kind][metric]:<10.3f}" for kind in kinds)
        print(f"| {result['name']:<40} | {cells} |")

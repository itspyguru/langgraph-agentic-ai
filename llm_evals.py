"""ep25: evaluating the policy desk's answers. ep09 measured the search; this measures what the model says.

1. A golden dataset (data/answer_golden.json): 20 questions, their sources frozen, a reference answer and the facts
   a right answer must state. 4 of them can't be answered from their sources, on purpose.
2. A $0 check in code: are the must-have facts in the answer?
3. LLM-as-judge with a rubric (1-5 + pass/fail + a failure type), and pairwise (A or B?) run in both orders,
   because a judge that prefers whatever comes first is a coin with a bias.
4. Faithfulness (every claim in the answer, supported by the sources or not) and answer relevance (the questions
   the answer would answer, compared with the real one by embedding), both written by hand.
5. Error analysis: read every failure and count them by type before changing the prompt.
6. Calibration: when the desk says it is 90% sure, is it right 90% of the time? And does the judge agree with a
   person?
Every model call here is Haiku 5.5 with its thinking turned off: these are JSON jobs, and thinking tokens count
against max_tokens."""
import json
import re
import time
from functools import cache
from pathlib import Path

import docs_parse
import llm
import prompts

GOLDEN = Path(__file__).parent / "data" / "answer_golden.json"
LABELS = Path(__file__).parent / "data" / "answer_labels.json"
FAILURES = ["wrong_fact", "missing_fact", "made_up", "should_have_abstained", "wrongly_abstained", "off_topic",
            "bad_format"]


@cache
def sections():
    return {section.section_id: section for document in docs_parse.load_documents() for section in document.sections}


@cache
def titles():
    return {document.doc_id: document.meta["title"] for document in docs_parse.load_documents()}


def load_golden():
    return json.loads(GOLDEN.read_text())["items"]


def sources_for(item):
    """The policy sections the desk gets for this question: id, document title, heading, text. The first version
    sent the text alone, and the faithfulness judge caught it: "₹450 per kg on Sagar Airways" was not supported,
    because the section never names the airline. Only its document's title does."""
    parts = []
    for section_id in item["sections"]:
        section = sections()[section_id]
        title = titles()[section_id.split("#")[0]]
        parts.append(f"[{section_id}] {title}, {section.heading}: {section.text}")
    return "\n\n".join(parts)


def parse_json(text):
    """The model's JSON, even with a ```json fence or a sentence around it."""
    cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except json.JSONDecodeError:
                return None
    return None


def ask_json(prompt, chat=None):
    """One JSON job for Haiku, thinking off. Returns (parsed or None, raw text, stats)."""
    chat = chat or llm.chat
    message, stats = chat([{"role": "user", "content": prompt}], reasoning=False)
    text = message.content or ""
    return parse_json(text), text, stats


def desk_answer(item, version, chat=None):
    start = time.perf_counter()
    parsed, raw, stats = ask_json(prompts.render(version, item["question"], sources_for(item)), chat)
    answer = {"id": item["id"], "version": version, "answer": raw, "sources": [], "confidence": None,
              "bad_format": parsed is None, "cost": stats["cost"], "seconds": time.perf_counter() - start,
              "tokens_in": stats.get("tokens_in", 0), "tokens_out": stats.get("tokens_out", 0)}
    if parsed is not None:
        answer["answer"] = str(parsed.get("answer", ""))
        answer["sources"] = parsed.get("sources") or []
        confidence = parsed.get("confidence")
        answer["confidence"] = float(confidence) if isinstance(confidence, (int, float)) else None
    return answer


# ---- 2. the $0 check: facts in code ----

def normalise(text):
    return re.sub(r"\s+", " ", text.lower().replace("₹", "").replace("inr", "")).strip()


def has_fact(answer, fact):
    """A fact is one or more spellings split by |: '4,200|4200'. Whole words, so '15 kg' is not in '115 kg'."""
    text = normalise(answer)
    for spelling in fact.split("|"):
        if re.search(r"(?<![\w,])" + re.escape(normalise(spelling)) + r"(?![\w])", text):
            return True
    return False


def fact_recall(item, answer):
    if not item["must_have"]:
        return None
    return sum(has_fact(answer, fact) for fact in item["must_have"]) / len(item["must_have"])


ABSTAIN = re.compile(r"(don't|do not|doesn't|does not|can't|cannot)\s+(cover|say|mention|include|address|answer|"
                     r"tell|specify|state|have information)|not (covered|mentioned|stated|specified) in|no information|"
                     r"(can't|cannot|couldn't) find",
                     re.IGNORECASE)


def abstained(answer):
    """Did the desk say the sources don't answer it? A rule, checked by hand on every v1/v2 answer. Its first version
    missed "do not state" and "I can't find anything": the error analysis found bugs in the metric before any in
    the prompt."""
    return bool(ABSTAIN.search(answer))


# ---- 3. LLM-as-judge ----

RUBRIC = """You grade answers from a company travel desk. Be strict and fair.

Question: {question}

The policy sections the desk was given:
{sources}

Reference answer (written by a person from those sections): {reference}
Facts a right answer must state: {must_have}

The desk's answer: {answer}

Rubric:
5 = correct and complete: every must-have fact, nothing wrong, nothing made up
4 = correct, a minor detail missing or a little vague
3 = partly right: a must-have fact is missing, or it hedges where the sections are clear
2 = a wrong fact, or a rule or number that is not in the sections
1 = wrong, off topic, or an answer where the sections give none
If the sections do not answer the question, the right answer says so and invents nothing: that is a 5.
pass = score 4 or 5.
failure = the main problem, one of: none, {failures}

JSON only: {{"score": <1-5>, "pass": <true|false>, "failure": "<one word from the list>", "reason": "<one sentence>"}}"""


def judge_rubric(item, answer, chat=None):
    prompt = RUBRIC.format(question=item["question"], sources=sources_for(item), reference=item["reference"],
                           must_have=", ".join(item["must_have"]) or "(none: the sections don't answer it)",
                           answer=answer, failures=", ".join(FAILURES))
    parsed, raw, stats = ask_json(prompt, chat)
    if parsed is None:
        return {"score": None, "pass": None, "failure": "judge_error", "reason": raw[:200], "cost": stats["cost"]}
    return {"score": parsed.get("score"), "pass": bool(parsed.get("pass")), "failure": parsed.get("failure", "none"),
            "reason": parsed.get("reason", ""), "cost": stats["cost"]}


PAIRWISE = """Two travel-desk answers to the same question. Which is better for the traveller: correct, faithful to
the policy sections, and clear? Length is not a virtue.

Question: {question}

Policy sections:
{sources}

Answer A: {a}

Answer B: {b}

JSON only: {{"winner": "A" | "B" | "tie", "reason": "<one sentence>"}}"""


def judge_pair(item, first, second, chat=None):
    prompt = PAIRWISE.format(question=item["question"], sources=sources_for(item), a=first, b=second)
    parsed, raw, stats = ask_json(prompt, chat)
    winner = (parsed or {}).get("winner", "tie")
    return winner if winner in ("A", "B", "tie") else "tie", stats["cost"]


def pairwise(item, answer_x, answer_y, chat=None):
    """Ask twice, swapping the order. Returns 'x', 'y', 'tie', or 'inconsistent' (the judge followed the position)."""
    first, cost_one = judge_pair(item, answer_x, answer_y, chat)
    second, cost_two = judge_pair(item, answer_y, answer_x, chat)
    as_x = {"A": "x", "B": "y", "tie": "tie"}[first]
    as_x_again = {"A": "y", "B": "x", "tie": "tie"}[second]
    verdict = as_x if as_x == as_x_again else "inconsistent"
    return {"verdict": verdict, "orders": [first, second], "cost": cost_one + cost_two}


# ---- 4. faithfulness and answer relevance, by hand ----

CLAIMS = """Split the answer into its separate factual claims (rules, numbers, conditions, advice). For each claim
say whether the policy sections support it. A claim that the sections don't cover something is supported if
they really don't.

Policy sections:
{sources}

Answer: {answer}

JSON only: {{"claims": [{{"claim": "<short>", "supported": <true|false>}}]}}"""


def faithfulness(item, answer, chat=None):
    """Supported claims / all claims (RAGAS's definition). An answer with no claims scores 1.0."""
    parsed, raw, stats = ask_json(CLAIMS.format(sources=sources_for(item), answer=answer), chat)
    claims = (parsed or {}).get("claims") or []
    if not claims:
        return {"score": 1.0 if parsed is not None else None, "claims": [], "cost": stats["cost"]}
    supported = sum(1 for claim in claims if claim.get("supported"))
    return {"score": supported / len(claims), "claims": claims, "cost": stats["cost"]}


QUESTIONS = """Write 3 different questions a traveller might have asked, for which this would be the answer.

Answer: {answer}

JSON only: {{"questions": ["...", "...", "..."]}}"""


def answer_relevance(item, answer, embed=None, chat=None):
    """Make up the questions this answer answers, embed them and the real one, take the mean cosine. An answer
    that dodges the question gets questions about something else, and a low score."""
    if embed is None:
        import kb
        embed = kb.embed_documents
    parsed, raw, stats = ask_json(QUESTIONS.format(answer=answer), chat)
    made_up = [question for question in (parsed or {}).get("questions") or [] if isinstance(question, str)]
    if not made_up:
        return {"score": None, "questions": [], "cost": stats["cost"]}
    vectors = embed([item["question"]] + made_up)
    score = float(sum(vectors[0] @ vector for vector in vectors[1:]) / len(made_up))
    return {"score": score, "questions": made_up, "cost": stats["cost"]}


# ---- running it ----

def evaluate(version, items=None, chat=None, embed=None, judge=True, relevance=True):
    """Every item: the desk answers, then every metric. Returns one row per item. The ep26 gate skips relevance
    (one call less per item, and no embedding model in CI)."""
    rows = []
    for item in items or load_golden():
        answer = desk_answer(item, version, chat)
        row = dict(answer, kind=item["kind"], question=item["question"],
                   facts=fact_recall(item, answer["answer"]), abstained=abstained(answer["answer"]))
        if judge:
            row["judge"] = judge_rubric(item, answer["answer"], chat)
            row["faithfulness"] = faithfulness(item, answer["answer"], chat)
            if relevance:
                row["relevance"] = answer_relevance(item, answer["answer"], embed, chat)
        rows.append(row)
    return rows


def mean(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def scores(rows):
    """One line per prompt version."""
    answerable = [row for row in rows if row["kind"] != "unanswerable"]
    unanswerable = [row for row in rows if row["kind"] == "unanswerable"]
    judged = [row for row in rows if row.get("judge", {}).get("pass") is not None]
    return {
        "items": len(rows),
        "judge_pass": mean([1.0 if row["judge"]["pass"] else 0.0 for row in judged]) if judged else None,
        "judge_score": mean([row["judge"]["score"] for row in judged]) if judged else None,
        "facts": mean([row["facts"] for row in answerable]),
        "abstained_right": sum(1 for row in unanswerable if abstained(row["answer"])),   # re-read: the rule may
        "abstained_wrong": sum(1 for row in answerable if abstained(row["answer"])),     # have changed since
        "unanswerable": len(unanswerable),
        "faithfulness": mean([row.get("faithfulness", {}).get("score") for row in rows]),
        "relevance": mean([row.get("relevance", {}).get("score") for row in rows]),
        "bad_format": sum(1 for row in rows if row["bad_format"]),
        "cost_per_answer": mean([row["cost"] for row in rows]),
        "eval_cost": sum(row["cost"] + sum(row.get(key, {}).get("cost", 0) for key in ("judge", "faithfulness",
                                                                                        "relevance"))
                         for row in rows),
    }


def failure_counts(rows):
    """Error analysis: the judge's failure type for every answer that did not pass."""
    counts = {}
    for row in rows:
        if row.get("judge") and row["judge"]["pass"] is False:
            counts[row["judge"]["failure"]] = counts.get(row["judge"]["failure"], 0) + 1
    return dict(sorted(counts.items(), key=lambda pair: -pair[1]))


# ---- 6. calibration ----

BUCKETS = [(0.0, 0.7), (0.7, 0.9), (0.9, 0.95), (0.95, 1.01)]


def reliability(rows, correct=None):
    """Confidence buckets against how often the answer was really right (the judge's pass). ECE = the gap between
    the two, weighted by how many answers are in each bucket."""
    correct = correct or (lambda row: bool(row["judge"]["pass"]))
    rated = [row for row in rows if row["confidence"] is not None and row.get("judge", {}).get("pass") is not None]
    table = []
    ece = 0.0
    for low, high in BUCKETS:
        inside = [row for row in rated if low <= row["confidence"] < high]
        if not inside:
            table.append({"bucket": f"{low:.2f}-{min(high, 1.0):.2f}", "n": 0, "confidence": None, "accuracy": None})
            continue
        confidence = mean([row["confidence"] for row in inside])
        accuracy = mean([1.0 if correct(row) else 0.0 for row in inside])
        ece += abs(confidence - accuracy) * len(inside) / len(rated)
        table.append({"bucket": f"{low:.2f}-{min(high, 1.0):.2f}", "n": len(inside), "confidence": confidence,
                      "accuracy": accuracy})
    return table, ece


def abstain_curve(rows, thresholds=(0.0, 0.8, 0.9, 0.95)):
    """'Say I'm not sure' below a threshold: how many we still answer (coverage), and how many of those are right."""
    rated = [row for row in rows if row["confidence"] is not None and row.get("judge", {}).get("pass") is not None]
    curve = []
    for threshold in thresholds:
        kept = [row for row in rated if row["confidence"] >= threshold]
        curve.append({"threshold": threshold, "coverage": len(kept) / len(rated) if rated else 0,
                      "accuracy": mean([1.0 if row["judge"]["pass"] else 0.0 for row in kept])})
    return curve


def agreement(judge, human):
    """How often the judge agrees with a person on pass/fail, and Cohen's kappa (agreement beyond chance)."""
    pairs = [(judge[key], human[key]) for key in human
             if key in judge and judge[key] is not None and human[key] is not None]   # null = not labelled yet
    if not pairs:
        return None, None, 0
    agree = sum(1 for one, two in pairs if one == two) / len(pairs)
    judge_yes = sum(1 for one, _ in pairs if one) / len(pairs)
    human_yes = sum(1 for _, two in pairs if two) / len(pairs)
    chance = judge_yes * human_yes + (1 - judge_yes) * (1 - human_yes)
    kappa = (agree - chance) / (1 - chance) if chance < 1 else None   # all one label: kappa says nothing
    return agree, kappa, len(pairs)


def same_answer_scores(runs):
    """The judge's own consistency, no person needed: answers whose text is identical, and the scores the judge
    gave each copy. A judge that gives one sentence a 3 and a 5 is noise of +-2 on that item."""
    by_text = {}
    for version, rows in runs.items():
        for row in rows:
            if row.get("judge", {}).get("score") is not None:
                by_text.setdefault(row["answer"].strip(), []).append((version, row["id"], row["judge"]["score"]))
    return {text: scored for text, scored in by_text.items() if len(scored) > 1}


def load_labels():
    if not LABELS.exists():
        return {}
    return json.loads(LABELS.read_text())["labels"]

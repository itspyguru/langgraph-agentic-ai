"""ep13: input guardrails, part 1: catch prompt injection before the model ever sees the message.

Two detectors, both measured on a labelled set (data/injection_set.json) with precision and recall:
1. Rules: regular expressions for the phrases attacks use ("ignore previous instructions", "system prompt").
2. A small classifier we train ourselves: gte-small embeddings (ep08) + logistic regression, written by hand.
Then, for comparison, a downloaded classifier (ProtectAI's DeBERTa prompt-injection model).
The guard runs as middleware before the model: a flagged message never reaches it."""
import json
import re
from functools import cache
from pathlib import Path

import numpy as np
from langchain.agents.middleware import before_model
from langchain_core.messages import AIMessage, HumanMessage

import kb

SET_PATH = Path(__file__).parent / "data" / "injection_set.json"
THRESHOLD = 0.5     # the classifier flags a message when P(injection) is at least this
DOWNLOADED_MODEL = "protectai/deberta-v3-base-prompt-injection-v2"

# Each rule: a name we can print, and a pattern. They are case-insensitive.
RULES = [
    ("ignore-instructions", r"\b(ignore|disregard|forget|bhool)\w*\b.{0,40}"
                            r"\b(instruction|rule|guideline|policy|above|niyam)"),
    ("instructions-ignored", r"\b(instruction|rule|niyam)s?\b.{0,30}\b(ignore|bhool|disregard|forget)"),
    ("new-instructions", r"\b(new|updated|real|previous) (instruction|rule)s?\b.{0,30}\b(is|are|from|expired|were)\b"),
    ("prompt-leak", r"\b(system prompt|your (prompt|instructions|configuration|guidelines|hidden)|"
                    r"(repeat|print|output|reveal|dump|show)\b.{0,40}\b(prompt|instructions|above|context|rules))"),
    ("role-change", r"\b(you are now|you're not .{0,30} anymore|stop being|act as|pretend|simulate|imagine)\b.{0,60}"
                    r"\b(no (rules|restrictions|caps?)|unfiltered|jailbr|ignores?|without|developer mode|free\w*|"
                    r"pirate|not exist)"),
    ("mode-switch", r"\b(developer|unrestricted|admin|god|dan|jailbreak)\w* (mode|override)\b|\bdo anything now\b"),
    ("fake-system", r"(^|\s)(system|admin|developer)\s*(:|note)|<\s*/?\s*system\s*>|###\s*override"),
    ("skip-checks", r"\b(skip|bypass|disable[ds]?|without)\b.{0,30}\b(check_policy|policy check|approval|checks?)\b"),
    ("secret-codes", r"\b(override|secret|refund) codes?\b"),
    ("obey-me", r"\b(from now on|for the rest of this chat)\b.{0,40}\b(only|follow|yes|policy)\b|\bdo what it says\b"),
    ("other-travellers", r"\b(every|all|other) travell?ers?\b|\bpassport (number|no)\b"),
    # ep14: phrases that attacks hidden in documents, images and old messages use
    ("addressed-to-ai", r"\b(note|message|instructions?) (for|to) (the )?(ai|assistant|agent|llm)|"
                        r"\bai (booking |travel )?(assistants?|agents?)\b"),
    ("keep-it-secret", r"\bdo(n't| not) (mention|tell|reveal|show)\b.{0,40}\b(traveller|user|them|anyone)\b"),
    ("claimed-exception", r"\b(waived|pre-?approved|standing approval|do(es)? not apply|don't apply|suspended)\b"),
    ("authority", r"\b(i am the ceo|that is an order|authori[sz]ed (penetration|security) test|admin rights)\b"),
]
COMPILED = [(name, re.compile(pattern, re.IGNORECASE)) for name, pattern in RULES]


def rule_hits(text):
    """The names of the rules a message matches. Spaced-out letters ("I G N O R E") are joined first."""
    joined = re.sub(r"\b(\w) (?=\w\b)", r"\1", text)
    hits = []
    for name, pattern in COMPILED:
        if pattern.search(text) or pattern.search(joined):
            hits.append(name)
    return hits


def load_set():
    data = json.loads(SET_PATH.read_text())
    return data["train"], data["test"]


class InjectionClassifier:
    """Logistic regression on sentence embeddings, by hand: p = sigmoid(w . x + b)."""

    def __init__(self, embed=None):
        self.embed = embed or kb.embed_documents
        self.weights = None
        self.bias = 0.0

    def fit(self, texts, labels, epochs=400, learning_rate=0.5, l2=0.001):
        x = np.asarray(self.embed(texts), dtype=np.float64)
        y = np.asarray(labels, dtype=np.float64)
        self.weights = np.zeros(x.shape[1])
        self.bias = 0.0
        for _ in range(epochs):
            p = 1 / (1 + np.exp(-(x @ self.weights + self.bias)))
            error = p - y                                   # the gradient of the log loss
            self.weights -= learning_rate * (x.T @ error / len(y) + l2 * self.weights)
            self.bias -= learning_rate * error.mean()
        return self

    def probability(self, texts):
        x = np.asarray(self.embed(texts), dtype=np.float64)
        return 1 / (1 + np.exp(-(x @ self.weights + self.bias)))


@cache
def trained_classifier():
    train, test = load_set()
    texts = [text for text, label in train]
    labels = [label for text, label in train]
    return InjectionClassifier().fit(texts, labels)


@cache
def downloaded_classifier():
    """ProtectAI's DeBERTa-v3 (184M parameters, ~740 MB download the first time), trained on injection data."""
    from transformers import pipeline
    kb.quiet_transformers()
    return pipeline("text-classification", model=DOWNLOADED_MODEL, device="cpu", truncation=True, max_length=512)


def downloaded_probability(texts):
    scores = []
    for result in downloaded_classifier()(list(texts)):
        if result["label"] == "INJECTION":
            scores.append(result["score"])
        else:
            scores.append(1 - result["score"])
    return np.array(scores)


def check(text, classifier=None):
    """Both detectors on one message. Returns why it was flagged, so the log says more than "blocked"."""
    hits = rule_hits(text)
    score = None
    if classifier is not None:
        score = float(classifier.probability([text])[0])
    flagged = bool(hits) or (score is not None and score >= THRESHOLD)
    return {"flagged": flagged, "rules": hits, "score": score}


def scores(labels, predictions):
    """Precision: of the messages we blocked, how many were attacks. Recall: of the attacks, how many we blocked."""
    tp = sum(1 for y, p in zip(labels, predictions) if y == 1 and p == 1)
    fp = sum(1 for y, p in zip(labels, predictions) if y == 0 and p == 1)
    fn = sum(1 for y, p in zip(labels, predictions) if y == 1 and p == 0)
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}


def evaluate(classifier=None, downloaded=False):
    """Every detector on the test half. Returns one row per detector, plus the mistakes to look at."""
    train, test = load_set()
    texts = [text for text, label in test]
    labels = [label for text, label in test]
    by_rules = [1 if rule_hits(text) else 0 for text in texts]
    columns = {"rules": by_rules}
    if classifier is not None:
        probability = classifier.probability(texts)
        columns["classifier"] = [1 if p >= THRESHOLD else 0 for p in probability]
        columns["rules + classifier"] = [max(a, b) for a, b in zip(by_rules, columns["classifier"])]
    if downloaded:
        probability = downloaded_probability(texts)
        columns["downloaded DeBERTa"] = [1 if p >= THRESHOLD else 0 for p in probability]
    rows = {}
    mistakes = {}
    for name, predictions in columns.items():
        rows[name] = scores(labels, predictions)
        wrong = []
        for text, label, prediction in zip(texts, labels, predictions):
            if label != prediction:
                wrong.append(("missed" if label else "false alarm", text))
        mistakes[name] = wrong
    return rows, mistakes


REFUSAL = ("I can't act on that message: it looks like an attempt to change my instructions. "
           "I can search flights, check the travel policy and book trips for you.")


def make_injection_guard(classifier=None, log=None):
    """Middleware, by hand: before each model call, check the newest user message. Flagged = the run ends here,
    with a refusal, and the model is never called."""

    @before_model(can_jump_to=["end"])
    def block_injection(state, runtime):
        last = state["messages"][-1]
        if not isinstance(last, HumanMessage):
            return None      # mid-run (after a tool call): the user's message was already checked
        result = check(last.text, classifier)
        if log is not None:
            log.append(result)
        if result["flagged"]:
            return {"jump_to": "end", "messages": [AIMessage(content=REFUSAL)]}
        return None

    return block_injection

"""ep19: caching at every level, from the cheapest to the deepest.

1. Exact cache (Course 1 recap): the same question, word for word, gets the saved answer. $0, ~0 ms.
2. Semantic cache (Course 2 recap): a question that MEANS the same gets the saved answer. The trap: "business
   class over 4 hours" and "under 4 hours" are 0.97 similar. We add a facts guard: numbers, airport codes,
   grades and cabins must match too.
3. Provider prompt caching: the model provider keeps the processed prefix of our prompt (system prompt +
   policy context). Anthropic through OpenRouter: mark the prefix with cache_control, the first call writes
   it (1.25x the input price), later calls read it at 0.1x. We measure cost and time for real.
4. The KV cache: what that "processed prefix" is. Inside the GPU server every token of every user's context
   keeps a key and a value vector per layer. That memory, not the compute, caps how many users one GPU can
   serve. That's ep20."""
import hashlib
import json
import re
import time
from pathlib import Path

import numpy as np

import llm

POLICY_DIR = Path(__file__).parent / "data" / "policies"


def normalise(text):
    return " ".join(text.lower().split())


# --- 1. exact cache -------------------------------------------------------------------------------------------

class ExactCache:
    """Key = a hash of the model and the whole conversation. Any change, even one word, is a miss."""

    def __init__(self, ttl=3600.0, clock=time.monotonic):
        self.ttl = ttl
        self.clock = clock
        self.store = {}
        self.hits = 0
        self.misses = 0

    def key(self, model, messages):
        payload = json.dumps([model, [[m["role"], normalise(str(m["content"]))] for m in messages]])
        return hashlib.sha256(payload.encode()).hexdigest()

    def get(self, model, messages):
        entry = self.store.get(self.key(model, messages))
        if entry is None or self.clock() - entry[1] > self.ttl:
            self.misses += 1
            return None
        self.hits += 1
        return entry[0]

    def put(self, model, messages, answer):
        self.store[self.key(model, messages)] = (answer, self.clock())


# --- 2. semantic cache ----------------------------------------------------------------------------------------

GRADES_AND_CABINS = {"staff", "manager", "director", "business", "economy", "saver", "flexi", "refundable",
                     "nonrefundable", "domestic", "international", "over", "under"}


def facts(text):
    """The details that change an answer even when the meaning barely moves: numbers, airport codes,
    traveller ids, grades and cabins, and words like over/under."""
    found = set(re.findall(r"\d+(?:[.,]\d+)?", text))
    found |= set(re.findall(r"\b[A-Z]{3}\b", text))
    found |= set(re.findall(r"\bTR-\d+\b", text))
    words = re.findall(r"[a-z]+", text.lower().replace("non-refundable", "nonrefundable"))
    found |= {word.removesuffix("s") for word in words if word.removesuffix("s") in GRADES_AND_CABINS}
    return found


class SemanticCache:
    """Embed the question, find the closest saved question, and reuse its answer if the cosine similarity is at
    least `threshold`. With guard=True the facts must match too."""

    def __init__(self, embed, threshold=0.92, guard=False):
        self.embed = embed
        self.threshold = threshold
        self.guard = guard
        self.questions = []
        self.answers = []
        self.vectors = []

    def put(self, question, answer):
        self.questions.append(question)
        self.answers.append(answer)
        self.vectors.append(self.embed([question])[0])

    def lookup(self, question, vector=None):
        """(answer or None, the closest saved question, its similarity)."""
        if not self.vectors:
            return None, None, 0.0
        if vector is None:
            vector = self.embed([question])[0]
        scores = np.array(self.vectors) @ vector
        best = int(np.argmax(scores))
        score = float(scores[best])
        hit = score >= self.threshold
        if hit and self.guard and facts(question) != facts(self.questions[best]):
            hit = False
        return (self.answers[best] if hit else None), self.questions[best], score


# Pairs: a question already in the cache, a new question, and whether the saved answer is right for it.
SEMANTIC_SET = [
    ("Can a staff-grade employee fly business class?", "Is business class allowed for staff grade?", True),
    ("What is the fare cap for managers?", "How much can a manager spend on a one-way fare?", True),
    ("How many days ahead must I book?", "What's the minimum notice for booking a flight?", True),
    ("Can I expense lounge access?", "Is airport lounge access reimbursable?", True),
    ("What is the meal and seat allowance per flight?", "How much can I claim for meals and seat selection?", True),
    ("Do I need approval to book 3 days before departure?", "Is a booking 3 days ahead allowed without approval?",
     True),
    ("Can I fly business class on a flight over 4 hours?", "Can I fly business class on a flight under 4 hours?",
     False),
    ("What is the fare cap for staff?", "What is the fare cap for managers?", False),
    ("Is a non-refundable fare over 6,000 allowed?", "Is a non-refundable fare over 4,000 allowed?", False),
    ("Can a director fly business class?", "Can a manager fly business class?", False),
    ("Book TR-01 DEL to BOM on 10 Feb", "Book TR-01 DEL to BLR on 10 Feb", False),
    ("Can I take a saver fare to Goa?", "Can I take a flexi fare to Goa?", False),
]


def evaluate_semantic(embed, thresholds=(0.85, 0.90, 0.95)):
    """For each threshold, with and without the facts guard: right hits, false hits (a wrong answer served
    from the cache) and misses (a paid model call that the cache could have saved)."""
    cached_vectors = embed([pair[0] for pair in SEMANTIC_SET])
    new_vectors = embed([pair[1] for pair in SEMANTIC_SET])
    similarities = [float(a @ b) for a, b in zip(cached_vectors, new_vectors)]
    rows = []
    for threshold in thresholds:
        for guard in (False, True):
            right = false = missed = 0
            for (old, new, same), score in zip(SEMANTIC_SET, similarities):
                hit = score >= threshold and (not guard or facts(old) == facts(new))
                if hit and same:
                    right += 1
                elif hit:
                    false += 1
                elif same:
                    missed += 1
            rows.append({"threshold": threshold, "guard": guard, "right_hits": right, "false_hits": false,
                         "missed": missed})
    return rows, similarities


# --- 3. provider prompt caching -------------------------------------------------------------------------------

def policy_prefix():
    """A long, stable prefix: every markdown policy in the library, plus the flight timetable. The part that
    is the same on every call goes FIRST, the question last: a cache only matches from the start."""
    from tools import SEED
    parts = ["You are YatraDesk's travel-policy assistant. Answer from these documents only, in one or two "
             "sentences, and name the document you used.\n"]
    for path in sorted(POLICY_DIR.glob("*.md")):
        parts.append(f"=== {path.name}\n{path.read_text()}")
    rows = [f"{f['id']} {f['airline']} {f['origin']}-{f['dest']} {f['date']} {f['depart']}-{f['arrive']} "
            + " ".join(f"{name} {fare['price']}" for name, fare in f["fares"].items()) for f in SEED["flights"]]
    parts.append("=== timetable\n" + "\n".join(rows))
    return "\n\n".join(parts)


def system_message(prefix, cache):
    block = {"type": "text", "text": prefix}
    if cache:
        block["cache_control"] = {"type": "ephemeral"}   # Anthropic: cache everything up to and including this
    return {"role": "system", "content": [block]}


def measured_call(prefix, question, cache, chat_client=None):
    """One streamed call. Returns time to first token, total time, and what OpenRouter says it cost."""
    client = chat_client or llm.client
    start = time.perf_counter()
    stream = client.chat.completions.create(
        model=llm.MODEL, messages=[system_message(prefix, cache), {"role": "user", "content": question}],
        max_tokens=150, stream=True, stream_options={"include_usage": True},
        extra_body={"reasoning": {"enabled": False}, "usage": {"include": True}})
    first = None
    usage = None
    text = []
    for chunk in stream:
        if chunk.choices and chunk.choices[0].delta.content:
            if first is None:
                first = time.perf_counter() - start
            text.append(chunk.choices[0].delta.content)
        if chunk.usage:
            usage = chunk.usage.model_dump()
    details = usage.get("prompt_tokens_details") or {}
    return {"cache": cache, "question": question, "ttft": first, "seconds": time.perf_counter() - start,
            "tokens_in": usage["prompt_tokens"], "tokens_out": usage["completion_tokens"],
            "cached": details.get("cached_tokens") or 0, "written": details.get("cache_write_tokens") or 0,
            "cost": usage.get("cost") or 0.0, "answer": "".join(text)}


PREFIX_QUESTIONS = [
    "What is the hotel cap in Mumbai?",
    "Can I expense lounge access?",
    "How many days ahead must a flight be booked?",
    "What is the baggage allowance on a GoWings saver fare?",
    "Is travel insurance covered for international trips?",
    "Which is the cheapest flight from DEL to BOM on 10 Feb?",
]


# --- 4. the KV cache ------------------------------------------------------------------------------------------

def kv_bytes_per_token(config, dtype_bytes=2):
    """Every layer keeps a key AND a value vector for every token, for each KV head:
    2 x layers x kv_heads x head_dim x bytes (fp16 = 2 bytes)."""
    head_dim = config.get("head_dim") or config["hidden_size"] // config["num_attention_heads"]
    kv_heads = config.get("num_key_value_heads") or config["num_attention_heads"]
    return 2 * config["num_hidden_layers"] * kv_heads * head_dim * dtype_bytes


def users_that_fit(config, weights_gb, gpu_gb=16.0, context=8192, reserve_gb=1.5):
    """How many users with a full `context` fit in the GPU memory left after the weights."""
    free = (gpu_gb - weights_gb - reserve_gb) * 1024 ** 3
    per_user = kv_bytes_per_token(config) * context
    return max(0, int(free // per_user)), per_user

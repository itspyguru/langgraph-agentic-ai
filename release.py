"""ep27: prompt versioning, a feature flag in Redis, and a 5% canary that rolls itself back.

1. Prompt versions with labels, by hand: every version is kept, "production" and "canary" are labels that point
   at one. Rolling back is moving a label, not editing text. Then the same with Langfuse's prompt management
   (create_prompt / get_prompt(label=) / update_prompt(new_labels=)), when the keys are in .env.
2. The flag in Redis: which version is stable, which is the canary, what share of travellers get the canary, and
   a state (canary / rolled_back / promoted). A traveller always lands in the same bucket (a hash of their id),
   so nobody flips between two prompts from one question to the next.
3. Online checks, because production has no reference answers: bad JSON, numbers in the answer that are not
   in the sources and can't be worked out from them (a made-up amount), and an answer that cites none of the
   sections it was given. Counted per version in Redis.
4. The watcher: once the canary has enough requests, if its bad rate is clearly worse than stable's (at least
   10 points worse, and a one-sided two-proportion z-test says it is not luck), it rolls back by itself.

Redis runs in compose (`docker compose up -d redis`, 127.0.0.1:6380)."""
import hashlib
import math
import os
import re
import time

import prompts

FLAG = "flag:desk-prompt"
REGISTRY = "prompts:policy-desk"
MIN_REQUESTS = 20         # don't judge the canary on fewer requests than this
MIN_GAP = 0.10            # it must be at least 10 points worse than stable...
MAX_P = 0.05              # ...and that gap must be unlikely to be luck
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6380/0")


def connect():
    import redis
    return redis.Redis.from_url(REDIS_URL, decode_responses=True, socket_timeout=2)


class MemoryRedis:
    """The Redis commands we use, in a dict: for tests, and for running without Redis."""

    def __init__(self):
        self.data = {}

    def hset(self, name, key=None, value=None, mapping=None):
        bucket = self.data.setdefault(name, {})
        if mapping:
            bucket.update({k: str(v) for k, v in mapping.items()})
        if key is not None:
            bucket[key] = str(value)

    def hget(self, name, key):
        return self.data.get(name, {}).get(key)

    def hgetall(self, name):
        return dict(self.data.get(name, {}))

    def hincrby(self, name, key, amount=1):
        bucket = self.data.setdefault(name, {})
        bucket[key] = str(int(bucket.get(key, 0)) + amount)
        return int(bucket[key])

    def delete(self, *names):
        for name in names:
            self.data.pop(name, None)

    def get(self, name):
        return self.data.get(name)

    def set(self, name, value, ex=None):
        self.data[name] = value

    def ping(self):
        return True


# ---- 1. prompt versions and labels, by hand ----

class PromptRegistry:
    """Versions are numbered 1, 2, 3 ... and never change. Labels point at versions."""

    def __init__(self, store):
        self.store = store

    def create(self, text, labels=()):
        version = int(self.store.hincrby(REGISTRY + ":meta", "latest", 1))
        self.store.hset(REGISTRY + ":versions", str(version), text)
        for label in labels:
            self.label(label, version)
        return version

    def label(self, label, version):
        self.store.hset(REGISTRY + ":labels", label, str(version))

    def get(self, label="production"):
        version = self.store.hget(REGISTRY + ":labels", label)
        if version is None:
            raise KeyError(f"no prompt has the label {label!r}")
        return int(version), self.store.hget(REGISTRY + ":versions", version)

    def labels(self):
        return {label: int(version) for label, version in self.store.hgetall(REGISTRY + ":labels").items()}


def as_template(version):
    """Our prompt with {{question}} and {{sources}} left in, Langfuse's variable syntax (and ours to fill in)."""
    return prompts.render(version, "{{question}}", "{{sources}}")


def fill(template, question, sources):
    return template.replace("{{question}}", question).replace("{{sources}}", sources)


def seed_registry(registry, versions=("v1", "v2", "v3", "v6")):
    """Our named versions, in order, as numbered ones: STABLE is production, v6 the canary candidate."""
    numbers = {}
    for name in versions:
        labels = ["production"] if name == prompts.STABLE else []
        numbers[name] = registry.create(as_template(name), labels)
    return numbers


def langfuse_push(client, versions=("v1", "v2", "v3", "v6")):
    """The same with Langfuse: each create_prompt is a new version; labels move with update_prompt."""
    numbers = {}
    for name in versions:
        labels = ["production"] if name == prompts.STABLE else []
        created = client.create_prompt(name="policy-desk", prompt=as_template(name), type="text", labels=labels,
                                       commit_message=f"our {name}")
        numbers[name] = created.version
    return numbers


# ---- 2. the flag ----

def start_canary(store, stable, canary, percent):
    store.delete(FLAG, "canary:" + stable, "canary:" + canary)
    store.hset(FLAG, mapping={"stable": stable, "canary": canary, "percent": percent, "state": "canary",
                              "reason": "", "changed_at": time.time()})


def bucket(user, salt="desk-prompt"):
    """0-99, the same for the same traveller every time."""
    return int(hashlib.sha256(f"{salt}:{user}".encode()).hexdigest()[:8], 16) % 100


def choose(store, user):
    flag = store.hgetall(FLAG)
    if not flag:
        return prompts.STABLE
    if flag["state"] == "canary" and bucket(user) < int(flag["percent"]):
        return flag["canary"]
    if flag["state"] == "promoted":
        return flag["canary"]
    return flag["stable"]


# ---- 3. online checks ----

NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def canonical(number):
    """'4,200' and '4200.00' are the same number."""
    text = repr(float(number.replace(",", "")))
    return text[:-2] if text.endswith(".0") else text


def numbers_in(text):
    return {canonical(match) for match in NUMBER.findall(text)}


def derived(numbers):
    """What the desk may work out from the numbers it was given: a + b, a - b, b% of a, a less b%. The first
    live canary flagged the stable prompt for "₹800 - ₹600 = ₹200" and "25% off ₹450 = ₹337.50": right answers."""
    values = [float(number) for number in numbers]
    found = set()
    for a in values:
        for b in values:
            for value in (a + b, a - b, a * b / 100, a * (1 - b / 100)):
                found.add(canonical(f"{value:.2f}"))
    return found


def unsupported_numbers(answer, sources, question=""):
    """Amounts, kg, days... in the answer that appear neither in the sources nor in the question ("12 hours
    before the flight" may be repeated back), and can't be worked out from them."""
    given = numbers_in(sources) | numbers_in(question)
    allowed = given | derived(given)
    return sorted(number for number in numbers_in(answer) if number not in allowed)


def uncited(answer, section_ids):
    """A grounded answer names at least one of the sections it was given, unless it says they don't cover it.
    The first live canary showed why this check is needed: v5 (no sources at all) mostly answered without
    numbers, so the made-up-number check missed it."""
    import llm_evals
    if llm_evals.abstained(answer["answer"]):
        return False
    return not set(answer.get("sources") or []) & set(section_ids)


def online_check(answer, section_ids, sources, question):
    """Bad = bad JSON, a made-up number, or no citation of a section we gave it."""
    made_up = unsupported_numbers(answer["answer"], sources, question)
    no_citation = uncited(answer, section_ids)
    return {"made_up": made_up, "uncited": no_citation,
            "bad": answer["bad_format"] or bool(made_up) or no_citation}


def record(store, version, bad, seconds):
    store.hincrby("canary:" + version, "requests", 1)
    store.hincrby("canary:" + version, "bad", 1 if bad else 0)
    store.hincrby("canary:" + version, "ms", int(seconds * 1000))


def counts(store, version):
    numbers = store.hgetall("canary:" + version)
    return int(numbers.get("requests", 0)), int(numbers.get("bad", 0)), int(numbers.get("ms", 0))


# ---- 4. the watcher ----

def z_test(bad_a, n_a, bad_b, n_b):
    """One-sided two-proportion z-test: is A's bad rate higher than B's? Returns z and the p-value."""
    pooled = (bad_a + bad_b) / (n_a + n_b)
    spread = math.sqrt(pooled * (1 - pooled) * (1 / n_a + 1 / n_b))
    if spread == 0:
        return 0.0, 1.0
    z = (bad_a / n_a - bad_b / n_b) / spread
    return z, 0.5 * math.erfc(z / math.sqrt(2))


def watch(store, promote_after=None):
    """Called after every canary request. Rolls back on its own; promotes only if asked to, after enough calls."""
    flag = store.hgetall(FLAG)
    if not flag or flag["state"] != "canary":
        return None
    n_canary, bad_canary, _ = counts(store, flag["canary"])
    n_stable, bad_stable, _ = counts(store, flag["stable"])
    if n_canary < MIN_REQUESTS or n_stable < MIN_REQUESTS:
        return None
    gap = bad_canary / n_canary - bad_stable / n_stable
    z, p = z_test(bad_canary, n_canary, bad_stable, n_stable)
    if gap >= MIN_GAP and p < MAX_P:
        reason = (f"canary {flag['canary']} bad {bad_canary}/{n_canary} vs stable {flag['stable']} "
                  f"{bad_stable}/{n_stable} (gap {gap:.0%}, z {z:.2f}, p {p:.4f})")
        store.hset(FLAG, mapping={"state": "rolled_back", "percent": 0, "reason": reason, "changed_at": time.time()})
        return {"action": "rolled_back", "reason": reason, "at": n_canary}
    if promote_after and n_canary >= promote_after and gap <= 0:
        store.hset(FLAG, mapping={"state": "promoted", "reason": f"{n_canary} canary requests, no worse",
                                  "changed_at": time.time()})
        return {"action": "promoted", "at": n_canary}
    return None


# ---- the simulation ($0): the same flag, counters and watcher, with a mock desk ----

def simulate(store, requests=4000, percent=5, bad_rates=None, seed=27, stable=prompts.STABLE, canary="v6"):
    """Travellers U-0000... ask in turn; the mock desk's answer is bad with a fixed chance per version."""
    import random
    rng = random.Random(seed)
    bad_rates = bad_rates or {stable: 0.03, canary: 0.25}
    start_canary(store, stable, canary, percent)
    served = {stable: 0, canary: 0}
    event = None
    canary_after_rollback = 0
    for number in range(requests):
        user = f"U-{rng.randrange(20000):05d}"
        version = choose(store, user)
        served[version] += 1
        if event is not None and version == canary:
            canary_after_rollback += 1
        record(store, version, rng.random() < bad_rates[version], 0.0)
        if event is None:
            event = watch(store)
            if event is not None:
                event["request"] = number + 1
    return {"served": served, "event": event, "flag": store.hgetall(FLAG),
            "canary_after_rollback": canary_after_rollback,
            "counts": {version: counts(store, version)[:2] for version in (stable, canary)}}


# ---- the live canary: real Haiku answers, the same flag and watcher ----

def serve(store, user, item, chat=None):
    """One traveller's question, answered by whichever prompt the flag gives them, checked online, counted."""
    import llm_evals
    version = choose(store, user)
    answer = llm_evals.desk_answer(item, version, chat)
    answer.update(online_check(answer, item["sections"], llm_evals.sources_for(item), item["question"]))
    answer["user"] = user
    record(store, version, answer["bad"], answer["seconds"])
    return answer


def live(store, requests=120, percent=25, stable=prompts.STABLE, canary="v4", seed=27, chat=None, workers=4):
    """Real traffic, in a fixed random order: questions from the golden set (1 in 5 can't be answered from its
    sources, about as often as in ep25), from 400 travellers. Four requests at a time, like a small server."""
    import random
    from concurrent.futures import ThreadPoolExecutor

    import llm_evals
    rng = random.Random(seed)
    items = llm_evals.load_golden()
    traffic = [(f"U-{rng.randrange(400):04d}", rng.choice(items)) for _ in range(requests)]
    start_canary(store, stable, canary, percent)
    answers = []
    events = []

    def one(pair):
        answer = serve(store, pair[0], pair[1], chat)
        event = watch(store)
        if event is not None:
            event["request"] = len(answers) + 1
            events.append(event)
        answers.append(answer)
        return answer
    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, traffic))
    return {"answers": answers, "events": events, "flag": store.hgetall(FLAG),
            "counts": {version: counts(store, version) for version in (stable, canary)}}

"""ep08: model calls we make while indexing are saved to disk, so a re-run costs $0.

Indexing asks the model for one thing per chunk (the context line in ep08, entities in ep12, a fake answer per
question in ep11). The same prompt always gets the same saved answer. The cache files are in git, so cloning the
repo and indexing costs nothing either. Delete a file in data/llm_cache/ to pay for fresh answers."""
import hashlib
import json
from pathlib import Path

import llm

CACHE_DIR = Path(__file__).parent / "data" / "llm_cache"


class Spend:
    """What the model calls in one job cost, and how many came from the cache."""

    def __init__(self):
        self.calls = 0
        self.cached = 0
        self.cost = 0.0

    def __str__(self):
        return f"{self.calls} model calls (${self.cost:.5f}), {self.cached} answers from the cache"


def load(kind):
    path = CACHE_DIR / f"{kind}.json"
    if path.exists():
        return json.loads(path.read_text())
    return {}


def save(kind, cache):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / f"{kind}.json"
    path.write_text(json.dumps(cache, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def ask(kind, prompt, spend=None, chat=None):
    """One user message in, the model's text out. chat is llm.chat unless a test passes a fake."""
    cache = load(kind)
    key = hashlib.sha256((llm.MODEL + "\n" + prompt).encode()).hexdigest()[:20]
    if key in cache:
        if spend is not None:
            spend.cached += 1
        return cache[key]
    if chat is None:
        chat = llm.chat
    message, stats = chat([{"role": "user", "content": prompt}])
    text = message.content.strip()
    cache[key] = text
    save(kind, cache)    # after every call, so a crash halfway keeps what we paid for
    if spend is not None:
        spend.calls += 1
        spend.cost += stats["cost"]
    return text

import json
import types
from pathlib import Path

import numpy as np

import caching


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_exact_cache_ignores_case_and_spaces_but_not_words():
    clock = Clock()
    cache = caching.ExactCache(ttl=10, clock=clock)
    asked = [{"role": "user", "content": "Can I expense lounge access?"}]
    cache.put("m", asked, "No.")
    assert cache.get("m", [{"role": "user", "content": "can I  EXPENSE lounge access?"}]) == "No."
    assert cache.get("m", [{"role": "user", "content": "Can I expense the lounge?"}]) is None
    assert cache.get("other-model", asked) is None
    clock.now = 11
    assert cache.get("m", asked) is None


def test_facts_catch_the_details_that_change_the_answer():
    assert caching.facts("over 4 hours") != caching.facts("under 4 hours")
    assert caching.facts("Book TR-01 DEL to BOM") != caching.facts("Book TR-01 DEL to BLR")
    assert caching.facts("fare cap for managers") == caching.facts("a manager's fare cap")
    assert caching.facts("non-refundable") == {"nonrefundable"}


def fixed_embed(table):
    def embed(texts):
        return np.array([table[text] for text in texts], dtype=np.float32)
    return embed


def test_semantic_cache_threshold_and_guard():
    table = {"What is the fare cap for staff?": np.array([1.0, 0.0]),
             "What is the fare cap for managers?": np.array([0.94, 0.3412]),
             "Fare cap for staff grade?": np.array([0.97, 0.2431])}
    cache = caching.SemanticCache(fixed_embed(table), threshold=0.9)
    cache.put("What is the fare cap for staff?", "₹7,000")
    assert cache.lookup("Fare cap for staff grade?")[0] == "₹7,000"
    assert cache.lookup("What is the fare cap for managers?")[0] == "₹7,000"   # the false hit
    cache.guard = True
    assert cache.lookup("What is the fare cap for managers?")[0] is None
    assert cache.lookup("Fare cap for staff grade?")[0] == "₹7,000"


def test_evaluate_semantic_counts():
    vectors = {}
    for old, new, same in caching.SEMANTIC_SET:
        vectors[old] = np.array([1.0, 0.0])
        vectors[new] = np.array([1.0, 0.0])
    rows, similarities = caching.evaluate_semantic(fixed_embed(vectors), thresholds=(0.9,))
    without, with_guard = rows
    assert without["false_hits"] == 6
    assert with_guard["false_hits"] == 0
    assert with_guard["right_hits"] == 6


def test_kv_bytes_per_token_matches_the_formula():
    configs = json.loads((Path(__file__).parent.parent / "data" / "kv_models.json").read_text())
    small = configs["Qwen/Qwen2.5-0.5B-Instruct"]
    assert caching.kv_bytes_per_token(small) == 2 * 24 * 2 * 64 * 2
    users, per_user = caching.users_that_fit(small, weights_gb=1.0, context=8192)
    assert per_user == 12288 * 8192
    assert users == 144


def test_prefix_is_stable_and_marked_for_caching():
    first = caching.policy_prefix()
    assert first == caching.policy_prefix()
    assert len(first) > 20_000
    message = caching.system_message(first, cache=True)
    assert message["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in caching.system_message(first, cache=False)["content"][0]


def test_measured_call_reads_cached_tokens_from_the_stream():
    def chunk(text=None, usage=None):
        choices = [types.SimpleNamespace(delta=types.SimpleNamespace(content=text))] if text else []
        usage_object = types.SimpleNamespace(model_dump=lambda: usage) if usage else None
        return types.SimpleNamespace(choices=choices, usage=usage_object)
    usage = {"prompt_tokens": 1000, "completion_tokens": 5,
             "prompt_tokens_details": {"cached_tokens": 990, "cache_write_tokens": 0}, "cost": 0.0001}
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return [chunk("No."), chunk(usage=usage)]
    client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=create)))
    result = caching.measured_call("prefix", "lounge?", True, chat_client=client)
    assert result["cached"] == 990
    assert result["answer"] == "No."
    assert sent["messages"][-1]["content"] == "lounge?"

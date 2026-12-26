"""ep27: prompt labels, the flag, sticky buckets, online checks, the z-test and automatic rollback ($0)."""
import types

import pytest

import prompts
import release
from release import MemoryRedis, PromptRegistry


def redis_is_up():
    try:
        return release.connect().ping()
    except Exception:
        return False


needs_redis = pytest.mark.skipif(not redis_is_up(), reason="docker compose up -d redis")


def test_registry_versions_never_change_labels_move():
    registry = PromptRegistry(MemoryRedis())
    numbers = release.seed_registry(registry)
    assert numbers == {"v1": 1, "v2": 2, "v3": 3, "v6": 4}
    version, text = registry.get("production")
    assert version == numbers[prompts.STABLE]
    assert "{{question}}" in text and "{{sources}}" in text
    registry.label("canary", numbers["v6"])
    registry.label("production", numbers["v3"])            # promote...
    registry.label("production", numbers[prompts.STABLE])  # ...and roll back: only a label moved
    assert registry.get("production")[0] == numbers[prompts.STABLE]
    assert registry.labels() == {"production": numbers[prompts.STABLE], "canary": 4}
    with pytest.raises(KeyError):
        registry.get("staging")


def test_template_fills_like_our_render():
    template = release.as_template("v3")
    assert release.fill(template, "Q?", "[x] y") == prompts.render("v3", "Q?", "[x] y")


def test_buckets_are_sticky_and_about_the_right_size():
    assert release.bucket("U-0001") == release.bucket("U-0001")
    store = MemoryRedis()
    release.start_canary(store, "v1", "v6", 5)
    chosen = [release.choose(store, f"U-{n:05d}") for n in range(10000)]
    share = chosen.count("v6") / len(chosen)
    assert 0.04 < share < 0.06
    assert all(release.choose(store, "U-00042") == release.choose(store, "U-00042") for _ in range(5))


def test_unsupported_numbers():
    sources = "Excess baggage costs ₹450 per kg at the airport, or 25% less when prepaid online."
    assert release.unsupported_numbers("It's ₹450 a kg, 25% less online.", sources) == []
    assert release.unsupported_numbers("Pets cost ₹2,500 each.", sources) == ["2500"]
    assert release.unsupported_numbers("12 hours before: ₹450", sources, "12 hours before the flight?") == []
    assert release.unsupported_numbers("25% less is ₹337.50 a kg", sources) == []          # worked out, not made up
    seats = "Seat selection can be expensed up to ₹600 per flight."
    assert release.unsupported_numbers("An ₹800 seat: you pay ₹200.", seats, "Can I expense an ₹800 seat?") == []
    assert release.unsupported_numbers("₹4,200.00", "costs 4200") == []


def test_uncited_unless_it_abstains():
    given = ["sg-baggage#excess-baggage"]
    assert release.uncited({"answer": "₹450 a kg.", "sources": []}, given)
    assert not release.uncited({"answer": "₹450 a kg.", "sources": ["sg-baggage#excess-baggage"]}, given)
    assert not release.uncited({"answer": "Our policies don't cover this.", "sources": []}, given)


def test_z_test():
    z, p = release.z_test(10, 40, 4, 400)
    assert z > 5 and p < 0.001
    z, p = release.z_test(1, 40, 10, 400)
    assert p > 0.4


def test_bad_canary_rolls_itself_back_and_stops_getting_traffic():
    result = release.simulate(MemoryRedis(), requests=4000, percent=5, bad_rates={"v1": 0.03, "v6": 0.25})
    assert result["event"]["action"] == "rolled_back"
    assert result["flag"]["state"] == "rolled_back"
    assert result["flag"]["percent"] == "0"
    assert result["canary_after_rollback"] == 0
    assert result["served"]["v6"] < 400
    assert result["event"]["at"] >= release.MIN_REQUESTS


def test_good_canary_is_left_alone():
    result = release.simulate(MemoryRedis(), requests=4000, percent=5, bad_rates={"v1": 0.03, "v6": 0.03},
                              stable="v1", canary="v6")
    assert result["event"] is None
    assert result["flag"]["state"] == "canary"


def test_promote_when_asked_and_no_worse():
    store = MemoryRedis()
    release.start_canary(store, "v1", "v6", 50)
    for _ in range(60):
        release.record(store, "v1", False, 0.1)
        release.record(store, "v6", False, 0.1)
    assert release.watch(store, promote_after=50)["action"] == "promoted"
    assert release.choose(store, "anyone") == "v6"


def test_serve_counts_a_made_up_number_as_bad():
    import llm_evals
    item = [item for item in llm_evals.load_golden() if item["id"] == "u1"][0]

    def chat(messages, tools=None, reasoning=True):
        text = '{"answer": "Yes, a cat costs ₹3,000 in the cabin.", "sources": ["x"], "confidence": 0.9}'
        return types.SimpleNamespace(content=text), {"cost": 0.0001}
    store = MemoryRedis()
    release.start_canary(store, "v1", "v4", 100)
    answer = release.serve(store, "U-1", item, chat)
    assert answer["version"] == "v4"
    assert answer["made_up"] == ["3000"]
    assert answer["uncited"] and answer["bad"]
    assert release.counts(store, "v4")[:2] == (1, 1)


@needs_redis
def test_the_same_flag_in_real_redis():
    store = release.connect()
    result = release.simulate(store, requests=3000, percent=5, bad_rates={"v1": 0.02, "v6": 0.30})
    assert result["event"]["action"] == "rolled_back"
    assert store.hget(release.FLAG, "state") == "rolled_back"
    store.delete(release.FLAG, "canary:v1", "canary:v6")

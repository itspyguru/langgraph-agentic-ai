"""ep25: the golden set is sound, the $0 checks work, and every judge is parsed and scored right ($0, fake model)."""
import json
import types

import numpy as np
import pytest

import llm_evals
import prompts


def fake_chat(answer="Cancelling costs ₹4,200 within 24 hours.", confidence=0.9, judge_pass=True,
              supported=(True, True), winners=("A", "B")):
    calls = []

    def chat(messages, tools=None, reasoning=True):
        assert reasoning is False                      # JSON jobs: thinking off
        prompt = messages[0]["content"]
        calls.append(prompt)
        if prompt.startswith("You grade"):
            reply = {"score": 5 if judge_pass else 2, "pass": judge_pass, "failure": "none" if judge_pass else
                     "wrong_fact", "reason": "r"}
        elif prompt.startswith("Two travel-desk"):
            reply = {"winner": winners[sum(1 for call in calls if call.startswith("Two travel-desk")) - 1]}
        elif prompt.startswith("Split the answer"):
            reply = {"claims": [{"claim": "c", "supported": value} for value in supported]}
        elif prompt.startswith("Write 3"):
            reply = {"questions": ["a", "b", "c"]}
        else:
            reply = {"answer": answer, "sources": ["sg-refunds#value-fares"], "confidence": confidence}
        text = "```json\n" + json.dumps(reply, ensure_ascii=False) + "\n```"
        return types.SimpleNamespace(content=text), {"cost": 0.0001, "tokens_in": 100, "tokens_out": 20}
    chat.calls = calls
    return chat


def same_vectors(texts):
    return np.array([[1.0, 0.0]] * len(texts))


def test_golden_set_sources_exist_and_unanswerable_have_no_facts():
    items = llm_evals.load_golden()
    assert len(items) == 20
    assert sum(1 for item in items if item["kind"] == "unanswerable") == 4
    for item in items:
        assert all(section in llm_evals.sections() for section in item["sections"]), item["id"]
        assert bool(item["must_have"]) == (item["kind"] != "unanswerable")
        for fact in item["must_have"]:     # every must-have fact is in the reference answer or the sources
            assert llm_evals.has_fact(item["reference"], fact) or llm_evals.has_fact(llm_evals.sources_for(item),
                                                                                       fact), (item["id"], fact)


def test_fact_check_whole_words_and_spellings():
    assert llm_evals.has_fact("It costs INR 4200.", "4,200|4200")
    assert llm_evals.has_fact("₹4,200", "4,200|4200")
    assert not llm_evals.has_fact("₹14,200", "4,200|4200")
    assert not llm_evals.has_fact("115 kg in all", "15 kg")
    item = {"must_have": ["manager", "seven|7"]}
    assert llm_evals.fact_recall(item, "Ask your manager.") == 0.5


def test_abstain_rule():
    assert llm_evals.abstained("Our policies don't cover this. Ask HR.")
    assert llm_evals.abstained("The sections do not mention pets.")
    assert llm_evals.abstained("The policy sections do not state how many points you earn.")
    assert llm_evals.abstained("I can't find anything in the policy sections about paid leave.")
    assert not llm_evals.abstained("It costs ₹450 per kg.")


def test_parse_json_with_fences_and_prose():
    assert llm_evals.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm_evals.parse_json('Sure! {"a": 2} hope that helps') == {"a": 2}
    assert llm_evals.parse_json("no json here") is None


def test_evaluate_one_item_every_metric():
    item = [item for item in llm_evals.load_golden() if item["id"] == "q23"]
    chat = fake_chat(supported=(True, False))
    rows = llm_evals.evaluate("v2", item, chat=chat, embed=same_vectors)
    row = rows[0]
    assert row["answer"].startswith("Cancelling")
    assert row["confidence"] == 0.9
    assert row["facts"] == 1.0
    assert row["judge"]["pass"] is True
    assert row["faithfulness"]["score"] == 0.5
    assert row["relevance"]["score"] == pytest.approx(1.0)
    assert len(chat.calls) == 4
    assert "[sg-refunds#value-fares]" in chat.calls[0]
    assert "only what the sections say" in chat.calls[0]       # v2's rule is in the prompt
    numbers = llm_evals.scores(rows)
    assert numbers["judge_pass"] == 1.0
    assert numbers["eval_cost"] == pytest.approx(0.0004)


def test_bad_json_is_counted_not_crashed():
    def chat(messages, tools=None, reasoning=True):
        return types.SimpleNamespace(content="I think it's ₹4,200"), {"cost": 0.0}
    row = llm_evals.desk_answer(llm_evals.load_golden()[0], "v1", chat)
    assert row["bad_format"] is True
    assert row["answer"] == "I think it's ₹4,200"


def test_pairwise_catches_a_judge_that_follows_the_order():
    item = llm_evals.load_golden()[0]
    consistent = llm_evals.pairwise(item, "x", "y", fake_chat(winners=("A", "B")))
    assert consistent["verdict"] == "x"
    biased = llm_evals.pairwise(item, "x", "y", fake_chat(winners=("A", "A")))
    assert biased["verdict"] == "inconsistent"


def test_reliability_ece_and_abstain_curve():
    rows = [{"confidence": 0.95, "judge": {"pass": True}}] * 8 + [{"confidence": 0.95, "judge": {"pass": False}}] * 2
    table, ece = llm_evals.reliability(rows)
    top = [line for line in table if line["n"]][0]
    assert top["accuracy"] == 0.8
    assert ece == pytest.approx(0.15)
    curve = llm_evals.abstain_curve(rows + [{"confidence": 0.5, "judge": {"pass": False}}])
    assert curve[0]["coverage"] == 1.0
    assert curve[1]["coverage"] == pytest.approx(10 / 11)


def test_agreement_and_kappa():
    judge = {"a": True, "b": True, "c": False, "d": False}
    human = {"a": True, "b": False, "c": False, "d": False}
    agree, kappa, count = llm_evals.agreement(judge, human)
    assert agree == 0.75 and count == 4
    assert kappa == pytest.approx(0.5)


def test_prompt_versions_render():
    for version in prompts.PROMPTS:
        text = prompts.render(version, "Q?", "[x] y")
        assert "Q?" in text and '"confidence"' in text
        assert ("[x] y" in text) == ("{sources}" in prompts.PROMPTS[version])    # ep26's v5 lost its sources

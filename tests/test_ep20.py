import ast
import base64
import runpy
from pathlib import Path

import own_model

ROOT = Path(__file__).resolve().parent.parent
BENCH = runpy.run_path(str(ROOT / "kaggle" / "bench_src.py"), run_name="bench")

LOG = """INFO 12-26 [gpu_model_runner.py] Model loading took 2.89 GiB and 30.1 seconds
INFO 12-26 [cuda.py] Using TRITON_ATTN backend.
INFO 12-26 [gpu_worker.py] Available KV cache memory: 9.12 GiB
INFO 12-26 [kv_cache_utils.py] GPU KV cache size: 341,568 tokens
INFO 12-26 [kv_cache_utils.py] Maximum concurrency for 4,096 tokens per request: 83.39x
"""


def test_read_log_finds_kv_cache_numbers(tmp_path):
    path = tmp_path / "server.log"
    path.write_text(LOG)
    found = BENCH["read_log"](str(path))
    assert found["kv_cache_tokens"] == 341568
    assert found["kv_cache_gib"] == 9.12
    assert found["max_concurrency"]["x"] == 83.39
    assert found["weights_gib"] == 2.89
    assert found["backends"] == ["TRITON_ATTN"]


def test_metric_sums_every_label():
    text = 'vllm:kv_cache_usage_perc{engine="0"} 0.25\nvllm:prefix_cache_hits_total{engine="0"} 30\n'
    assert BENCH["metric"](text, "vllm:kv_cache_usage_perc") == 0.25
    assert BENCH["metric"](text, "vllm:missing") is None


def test_kernel_file_carries_gateway_and_prefix(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_kaggle_bench", ROOT / "scripts" / "make_kaggle_bench.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "ROOT", tmp_path)
    (tmp_path / "kaggle" / "bench").mkdir(parents=True)
    (tmp_path / "kaggle" / "bench_src.py").write_text((ROOT / "kaggle" / "bench_src.py").read_text())
    (tmp_path / "gateway.py").write_text((ROOT / "gateway.py").read_text())
    (tmp_path / "data" / "policies").mkdir(parents=True)
    for name in module.PREFIX_FILES:
        (tmp_path / "data" / "policies" / name).write_text((ROOT / "data" / "policies" / name).read_text())
    module.build("vllm==0.0.0", "TRITON_ATTN")
    built = (tmp_path / "kaggle" / "bench" / "bench.py").read_text()
    ast.parse(built)
    assert base64.b64encode((ROOT / "gateway.py").read_bytes()).decode() in built
    assert "VLLM_BACKEND', 'TRITON_ATTN'" in built


SAMPLE = {"gpu": "Tesla T4", "versions": "x", "runs": [
    {"label": "prefix-on", "kv_cache_tokens": 100_000,
     "load": [{"users": 4, "ttft_p50": 0.1, "ttft_p95": 0.2, "tokens_per_s_total": 200, "tokens_per_s_per_user": 50,
               "kv_peak_perc": 8.0, "prefix_hits": 90, "prefix_queries": 100}],
     "single_copy": {"tokens_per_s": 40.0}, "single_free": {"tokens_per_s": 40.0}},
    {"label": "spec-ngram", "single_copy": {"tokens_per_s": 80.0, "acceptance": 0.7},
     "single_free": {"tokens_per_s": 44.0, "acceptance": 0.2}},
    {"label": "spec-draft", "error": "Traceback\nValueError: draft models are not supported"},
]}


def test_rows_from_results():
    row = own_model.load_rows(SAMPLE)[0]
    assert row["kv_tokens_per_user"] == 2000
    assert row["prefix_hit_rate"] == 0.9
    rows = {row["server"]: row for row in own_model.speculative_rows(SAMPLE)}
    assert rows["spec-ngram"]["single_copy_speedup"] == 2.0
    assert "not supported" in rows["spec-draft"]["error"]


def test_own_model_is_model_a_in_the_gateway():
    routes = own_model.own_routes("http://127.0.0.1:8000/v1")
    assert [route.provider.name for route in routes] == ["qwen-own", "haiku-5.5", "gemini-flash-lite"]

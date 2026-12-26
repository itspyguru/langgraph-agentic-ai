"""ep20: our own model as a provider in ep18's gateway.

vLLM serves an OpenAI-compatible API (/v1/chat/completions), so the gateway needs no new code: an
OpenAIProvider with our server's URL becomes model A, and Haiku through OpenRouter moves to model B.
We ran the server and the benchmark on a free Kaggle T4 (kaggle/bench_src.py). The numbers it measured are
in docs/ep20-vllm-t4.json, and `python cli.py ep20 results` prints them."""
import json
from pathlib import Path

from gateway import OpenAIProvider, Route, default_routes

RESULTS = Path(__file__).parent / "docs" / "ep20-vllm-t4.json"


def own_routes(base_url, model="qwen-1.5b"):
    """Our server first (free per call once the GPU is paid for), then the paid models as fallbacks."""
    own = OpenAIProvider("qwen-own", model, base_url, "none", max_tokens=300)
    return [Route(own, timeout=15, attempts=2)] + default_routes()


def load_results(path=RESULTS):
    return json.loads(Path(path).read_text())


def run_by_label(results, label):
    for run in results["runs"]:
        if run.get("label") == label:
            return run
    return None


def load_rows(results):
    """One row per (server, users): TTFT, tokens/s and KV-cache use, and KV per user."""
    rows = []
    for run in results["runs"]:
        kv_tokens = run.get("kv_cache_tokens")
        for key in ["load", "load_unique_prefix"]:
            for row in run.get(key, []):
                per_user = None
                if kv_tokens and row["users"]:
                    per_user = row["kv_peak_perc"] / 100 * kv_tokens / row["users"]
                hit_rate = None
                if row.get("prefix_queries"):
                    hit_rate = row["prefix_hits"] / row["prefix_queries"]
                rows.append({"server": run["label"] + (" (unique prefix)" if key == "load_unique_prefix" else ""),
                             "users": row["users"], "ttft_p50": row["ttft_p50"], "ttft_p95": row["ttft_p95"],
                             "tps_total": row["tokens_per_s_total"], "tps_user": row["tokens_per_s_per_user"],
                             "kv_peak": row["kv_peak_perc"], "kv_tokens_per_user": per_user,
                             "prefix_hit_rate": hit_rate})
    return rows


def speculative_rows(results):
    base = run_by_label(results, "prefix-on")
    rows = []
    for run in results["runs"]:
        if not (run["label"] == "prefix-on" or run["label"].startswith("spec-")):
            continue
        if "error" in run:
            rows.append({"server": run["label"], "error": run["error"].strip().splitlines()[-1][:160]})
            continue
        row = {"server": run["label"]}
        for task in ["single_copy", "single_free"]:
            if task in run:
                row[task] = run[task]["tokens_per_s"]
                row[task + "_acceptance"] = run[task].get("acceptance")
                if base and task in base:
                    row[task + "_speedup"] = run[task]["tokens_per_s"] / base[task]["tokens_per_s"]
        rows.append(row)
    return rows

"""ep20: build kaggle/bench/bench.py, the one file a Kaggle script kernel runs.

A script kernel uploads a single file, so this one carries our gateway.py (base64) and the policy text the
benchmark uses as its shared prefix. Then: cd kaggle/bench && kaggle kernels push -p .

    python scripts/make_kaggle_bench.py [--vllm "vllm==0.36.0"] [--backend TRITON_ATTN]"""
import argparse
import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFIX_FILES = ["co-travel-policy.md", "co-approvals.md", "co-expenses.md"]


def build(vllm_spec, backend):
    gateway = base64.b64encode((ROOT / "gateway.py").read_bytes()).decode()
    prefix = "You are YatraDesk's travel-policy assistant. Answer from this policy only, in one or two sentences.\n\n"
    prefix += "\n\n".join((ROOT / "data" / "policies" / name).read_text() for name in PREFIX_FILES)
    header = [
        "# Built by scripts/make_kaggle_bench.py from kaggle/bench_src.py: edit that file, not this one.",
        "import base64",
        "import os",
        "import sys",
        "",
        f"os.environ.setdefault('VLLM_SPEC', {vllm_spec!r})",
    ]
    if backend:
        header.append(f"os.environ.setdefault('VLLM_BACKEND', {backend!r})")
    header += [
        "os.makedirs('/kaggle/working', exist_ok=True)",
        "with open('/kaggle/working/gateway.py', 'wb') as handle:",
        f"    handle.write(base64.b64decode({gateway!r}))",
        "sys.path.insert(0, '/kaggle/working')",
        "with open('/kaggle/working/prefix.txt', 'w') as handle:",
        f"    handle.write({prefix!r})",
        "",
    ]
    source = (ROOT / "kaggle" / "bench_src.py").read_text()
    (ROOT / "kaggle" / "bench" / "bench.py").write_text("\n".join(header) + "\n" + source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vllm", default="vllm")
    parser.add_argument("--backend")
    args = parser.parse_args()
    build(args.vllm, args.backend)

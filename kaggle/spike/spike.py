"""ep20 spike, run on a free Kaggle T4: does the current vLLM run on a T4 (compute capability 7.5)?

The T4 is a Turing card from 2018: 16 GB, fp16 but no bf16, and no FlashAttention 2 (that needs 8.0).
We install the newest vLLM, load a small Apache-2.0 model in fp16 and generate. If it fails, we try other
attention backends, then older vLLM versions. Everything goes to /kaggle/working/spike.json."""
import json
import subprocess
import sys
import time

RESULTS = {"attempts": []}
MODEL = "Qwen/Qwen2.5-0.5B-Instruct"   # Apache 2.0

TRY = '''
import json, time, sys
import torch, vllm
from vllm import LLM, SamplingParams
info = {"vllm": vllm.__version__, "torch": torch.__version__, "cuda": torch.version.cuda,
        "capability": list(torch.cuda.get_device_capability()), "gpu": torch.cuda.get_device_name()}
print("INFO", json.dumps(info), flush=True)
start = time.time()
llm = LLM(MODEL, dtype="half", gpu_memory_utilization=0.85, max_model_len=4096, enforce_eager=EAGER)
info["load_s"] = round(time.time() - start, 1)
start = time.time()
out = llm.generate(["Name three cities in India."] * 8, SamplingParams(max_tokens=64, temperature=0))
info["gen_s"] = round(time.time() - start, 2)
info["sample"] = out[0].outputs[0].text[:200]
info["tokens"] = sum(len(o.outputs[0].token_ids) for o in out)
print("RESULT", json.dumps(info), flush=True)
'''


def sh(command, timeout=1800, env=None):
    start = time.time()
    try:
        done = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout, env=env)
        return done.returncode, (done.stdout + done.stderr), time.time() - start
    except subprocess.TimeoutExpired as error:
        return -9, str(error.stdout or "") + "\nTIMEOUT", time.time() - start


def attempt(label, version, backend=None, eager=False):
    import os
    print(f"== {label}", flush=True)
    record = {"label": label, "version": version, "backend": backend, "eager": eager}
    if version is not None:
        spec = "vllm" if version == "latest" else f"vllm=={version}"
        code, out, seconds = sh(f"{sys.executable} -m pip install -q '{spec}'")
        record["install_s"] = round(seconds)
        record["install_rc"] = code
        if code != 0:
            record["error"] = out[-3000:]
            RESULTS["attempts"].append(record)
            save()
            return False
    env = dict(os.environ)
    if backend:
        env["VLLM_ATTENTION_BACKEND"] = backend
    script = TRY.replace("MODEL", repr(MODEL)).replace("EAGER", str(eager))
    with open("/kaggle/working/try.py", "w") as handle:
        handle.write(script)
    code, out, seconds = sh(f"{sys.executable} /kaggle/working/try.py", timeout=1200, env=env)
    record["run_s"] = round(seconds)
    record["rc"] = code
    for line in out.splitlines():
        if line.startswith("INFO "):
            record["info"] = json.loads(line[5:])
        if line.startswith("RESULT "):
            record["result"] = json.loads(line[7:])
    backend_lines = [line for line in out.splitlines() if "backend" in line.lower() and "attention" in line.lower()]
    record["backend_log"] = backend_lines[:6]
    if "result" not in record:
        record["error"] = out[-4000:]
    RESULTS["attempts"].append(record)
    save()
    print(json.dumps(record)[:3000], flush=True)
    return "result" in record


def save():
    with open("/kaggle/working/spike.json", "w") as handle:
        json.dump(RESULTS, handle, indent=1)


code, out, _ = sh("nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv")
RESULTS["nvidia_smi"] = out.strip()
code, out, _ = sh(f"{sys.executable} -V; {sys.executable} -m pip list 2>/dev/null | grep -i -E '^(torch|vllm|transformers) '")
RESULTS["preinstalled"] = out.strip()
save()
print(RESULTS, flush=True)

ok = attempt("newest vLLM, default backend", "latest")
if not ok:
    for backend in ["TRITON_ATTN", "FLASHINFER", "FLEX_ATTENTION"]:
        if attempt(f"newest vLLM, {backend}", None, backend=backend):
            ok = True
            break
if not ok:
    ok = attempt("newest vLLM, eager, TRITON_ATTN", None, backend="TRITON_ATTN", eager=True)
if not ok:
    for version in ["0.30.0", "0.20.0", "0.10.2"]:
        if attempt(f"vLLM {version}", version):
            ok = True
            break
RESULTS["verdict"] = "ok" if ok else "no vLLM version ran"
save()
print("VERDICT", RESULTS["verdict"], flush=True)

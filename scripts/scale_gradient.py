"""First-update counterfactual. All inputs come from paired training traces, never from a test task."""
from __future__ import annotations
import argparse
import datetime as dt
import fcntl
import gzip
import hashlib
import json
import math
import os
import shlex
import subprocess

from audit import ROOT, read, trace
from checkpoints import allowed, sha256
from horizon import components
from scale_plan import BRANCHES, lock_json

OUT = ROOT/"results/ablation-scale-full/gradient.json"
SCRIPT = ROOT/"scripts/gradient_probe.py"
MINIMUM_SECONDS = 480


def build_request():
    entries, traces, settings = [], [], []
    for run in BRANCHES:
        folder = ROOT / "runs" / run
        cfg = read(folder/"config.json")
        assert cfg == read(ROOT/"configs"/(run+".json"))
        settings.append(cfg)
        row = next(r for r in read(folder/"train.json") if "audit" in r)
        assert row["audit"]["step"] == 1 and row["audit"]["policy_before"] == row["policy"]
        assert row["task"] in read(folder/"split.json")["train"]
        group = trace(folder/(row["name"]+".json.gz"))
        assert group["mode"]=="train" and group["policy"] == row["policy"]
        entries.append(row)
        traces.append(group["trajectories"])
    full, zero = entries
    assert all(full[k] == zero[k] for k in ("seed","task","name","policy"))
    cfg = settings[0]
    assert cfg["lam"] == .2 and settings[1] == dict(cfg, lam=0)
    items, far_turns, any_turns, far_tokens, any_tokens = [], 0, 0, 0, 0
    for x,y in zip(*traces,strict=True):
        assert x["reward"] == y["reward"] and x["rloo"] == y["rloo"]
        terms = components(x["steps"],cfg["lam"])
        for s,t,lags in zip(x["steps"], y["steps"], terms, strict=True):
            assert all(s[k] == t[k] for k in ("prompt_ids","output_ids","policy","before","after"))
            assert full["policy"] == s["policy"]
            assert t["credit"]["backward"] == 0
            assert all(s["credit"][k] == t["credit"][k] for k in ("delta","fmt"))
            diff = s["advantage"]-t["advantage"]
            assert math.isclose(diff,s["credit"]["backward"],abs_tol=1e-12)
            far = math.fsum(a+b for lag,a,b in lags if lag>=5)
            near = math.fsum(a+b for lag,a,b in lags if lag<5)
            assert math.isclose(diff,near+far,abs_tol=1e-12)
            n = len(s["output_ids"])
            if abs(far)>1e-12:
                far_turns += 1
                far_tokens += n
            if abs(diff)>1e-12:
                any_turns += 1
                any_tokens += n
            items.append(dict(prompt_ids=s["prompt_ids"], output_ids=s["output_ids"],
                              full=s["advantage"], noback=t["advantage"], near_only=s["advantage"]-far))
    tokens = sum(len(s["output_ids"]) for s in items)
    assert all(r["audit"]["trained_tokens"] == tokens and r["audit"]["turns"] == len(items) for r in entries)
    request = dict(items=items, policy=full["policy"], kl=cfg["kl"], worker_sha256=sha256(ROOT/"mile/worker.py"))
    raw = json.dumps(request, sort_keys=True, allow_nan=False, separators=(",",":")).encode()
    design = dict(group=full["name"], seed=full["seed"], policy=full["policy"], turns=len(items), tokens=tokens,
                  affected_turns=any_turns, affected_tokens=any_tokens, lag5_turns=far_turns, lag5_tokens=far_tokens,
                  input_sha256=hashlib.sha256(raw).hexdigest(), worker_sha256=request["worker_sha256"],
                  probe_sha256=sha256(SCRIPT), min_excluded_distance=5)
    return design, raw, {k:r["audit"]["epochs"][0] for k,r in zip(("full","noback"),entries)}


def validate(design, result, epochs):
    assert result["updated"] is False
    assert result["input_sha256"] == design["input_sha256"]
    assert result["worker_sha256"] == design["worker_sha256"]
    assert result["status"]["policy"] == design["policy"] and result["status"]["step"] == 0
    metrics = result["metrics"]
    for key in ("full","noback"):
        assert math.isclose(epochs[key]["loss"], metrics[key]["loss"], abs_tol=1e-7)
        assert math.isclose(epochs[key]["grad_norm"], metrics[key]["norm"], rel_tol=1e-4)
    for key in ("duplicate","near_only","noback"):
        a, b = metrics["full"]["norm"], metrics[key]["norm"]
        d = metrics[key]["distance"]
        assert a > 0 and b > 0 and d >= 0
        assert math.isclose(d/a, metrics[key]["relative_to_full"], abs_tol=1e-9)
        assert math.isclose((a*a+b*b-d*d)/(2*a*b),metrics[key]["cosine"],abs_tol=1e-9)
    assert abs(metrics["full"]["loss"] - metrics["duplicate"]["loss"]) < 1e-7


def execute(raw):
    """Send the fixed script and the same training token fields to the already authorized host."""
    if not os.environ.get("MILE_STOP_AT") or not os.environ.get("MILE_SSH"):
        raise RuntimeError("An authorized host and explicit deadline are required")
    for name in ("scale-study","scale-matched","scale-reserve"):
        assert (ROOT/"results"/name/"summary.json").is_file()
    repeat = read(ROOT/"results/scale-repeat/budget.json")
    if repeat["run"]:
        assert (ROOT/"results/scale-repeat/combined.json").is_file()
    now = dt.datetime.now(dt.timezone.utc)
    end = dt.datetime.fromisoformat(os.environ["MILE_STOP_AT"])
    if (end-now).total_seconds() < MINIMUM_SECONDS:
        raise TimeoutError("Insufficient authorized time for the optional gradient probe")
    bound = int(allowed(440))
    ssh = shlex.split(os.environ["MILE_SSH"])
    root = shlex.quote(os.environ.get("MILE_WORKDIR", "/root/autodl-tmp/mile"))
    code = shlex.quote(SCRIPT.read_text(encoding="utf8"))
    command = (f"cd {root} && export PATH=$PWD/venv/bin:/root/miniconda3/bin:$PATH "
               "HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_PROGRESS_BARS=1 "
               "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false "
               f"&& timeout -k 10s {bound-25}s python -u -c {code}")
    output = subprocess.run([*ssh,command],input=gzip.compress(raw),timeout=bound,check=True,stdout=subprocess.PIPE)
    return json.loads(output.stdout)


def main(action):
    design, raw, epochs = build_request()
    print(design, flush=True)
    if action == "check-input":
        return
    if action == "run" and not OUT.exists():
        with (ROOT/"runs/.paired.lock").open("a") as lock, (ROOT/"runs/.guided.lock").open("a") as second:
            for handle in (lock,second):
                fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            result = execute(raw)
            lock_json(OUT,dict(design=design, result=result))
    cached = read(OUT)
    assert cached["design"] == design
    validate(design,cached["result"],epochs)
    print(cached["result"]["metrics"],flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["check-input","run","offline"])
    main(p.parse_args().action)

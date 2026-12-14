"""One-off bounded model checks on an already prepared, authorized SSH host."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex

from audit import ROOT, read
from checkpoints import remote, allowed, sha256


def read_gpu(args, timeout):
    if not os.getenv("MILE_STOP_AT") or not os.getenv("MILE_SSH"):
        raise RuntimeError("Set an authorized destination and explicit deadline first")
    seconds = int(allowed(timeout))
    cmd = ("export PATH=$PWD/venv/bin:/root/miniconda3/bin:$PATH "
           "HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_PROGRESS_BARS=1 "
           "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false; "
           f"timeout -k 10s {max(1,seconds-25)}s python -u "+shlex.join(args))
    return json.loads(remote("("+cmd+")",timeout=seconds))


def record(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():
        if read(path)!=data:
            raise FileExistsError(path)
    else:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data,ensure_ascii=False)+"\n",encoding="utf8")
        tmp.replace(path)
    print(path.name,data,flush=True)


def verify_adapter(name):
    if not re.fullmatch(r"[a-z0-9_-]+",name):
        raise ValueError(name)
    root = ROOT/"runs"/name
    events = [json.loads(s) for s in (root/"events.jsonl").read_text(encoding="utf8").splitlines()]
    assert any(e.get("event")=="completed" and e["mode"] in ("all","train") and not e.get("first_pass") for e in events)
    last = [e for e in read(root/"train.json") if "audit" in e][-1]
    assert last["checkpoint"]==f"runs/{name}/step-{last['audit']['step']:03d}"
    out = ROOT/"results"/name/"peft-load.json"
    info = read(out) if out.exists() else read_gpu(["scripts/load_adapter.py",last["checkpoint"],"--demo"],240)
    assert info["policy"]==last["audit"]["policy"] and info["step"]==last["audit"]["step"]
    assert info["mean_absolute_logit_delta"]>0
    record(out,info)


def memory(context, length, batch):
    out = ROOT/"results/scale-dev"/f"memory-{context}-{length}-{batch}.json"
    info = read(out) if out.exists() else read_gpu(["scripts/scale_memory.py","--context",str(context),
                                                   "--max-new",str(length),"--batch",str(batch)],600)
    assert not info["updated"] and info["grad_norm"]>0
    assert info["worker_sha256"] == sha256(ROOT/"mile/worker.py")
    assert info["script_sha256"] == sha256(ROOT/"scripts/scale_memory.py")
    assert (info["context"],info["response_tokens"],info["generation_batch"]) == (context,length,batch)
    record(out,info)
    if info["reserve_gib"] < 6.:
        raise RuntimeError("Less than 6 GiB reserve at full context, reduce the limit before formal runs.")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="action",required=True)
    sub.add_parser("adapter").add_argument("runs",nargs="+")
    mem=sub.add_parser("memory")
    mem.add_argument("--context",type=int,default=10240)
    mem.add_argument("--max-new",type=int,default=768)
    mem.add_argument("--batch",type=int,default=6)
    a=p.parse_args()
    if a.action=="adapter":
        for run in a.runs:
            verify_adapter(run)
    else:
        memory(a.context,a.max_new,a.batch)

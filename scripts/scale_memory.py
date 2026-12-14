"""GPU-only stress test. No optimizer steps, test tasks, network reads or checkpoints."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import torch
from mile.worker import Actor, clipped_objective, digest


def measure(context=10240, length=768, batch=6):
    if length < 1 or context <= length or batch < 1:
        raise ValueError("invalid dimensions")
    start = time.monotonic()
    actor = Actor()
    initial = actor.policy
    base = actor.tok.encode("def double(x):\n    return x * 2\n", add_special_tokens=False)
    prefix = (base * (1 + context // len(base)))[:context-length]
    inp = torch.tensor([prefix] * batch, device="cuda")
    torch.cuda.reset_peak_memory_stats()
    with torch.inference_mode():
        out = actor.model.generate(input_ids=inp, attention_mask=torch.ones_like(inp),
            min_new_tokens=length,max_new_tokens=length,use_cache=True,temperature=1.0,
            top_k=20,top_p=0.95,do_sample=True,pad_token_id=actor.tok.pad_token_id,
            eos_token_id=actor.eos,return_dict_in_generate=False,disable_compile=True)
        assert tuple(out.shape) == (batch, context)
        item = dict(prompt_ids=prefix, output_ids=out[0,-length:].tolist())
    del out, inp
    torch.cuda.synchronize()
    generation = actor.status()["peak_gib"]
    torch.cuda.reset_peak_memory_stats()
    with torch.no_grad():
        old = actor.logp(item)
        with actor.model.disable_adapter():
            reference = actor.logp(item)
    current = actor.logp(item)
    loss, _, ratio = clipped_objective(current, old, reference, 1., 0.001)
    loss.mean().backward()
    norm = torch.nn.utils.clip_grad_norm_(actor.params, 1., error_if_nonfinite=True).item()
    assert norm > 0 and math.isfinite(norm) and torch.allclose(ratio, torch.ones_like(ratio))
    assert actor.step == 0 and initial == digest(actor.state())
    total = torch.cuda.get_device_properties(0).total_memory/2**30
    train = actor.status()["peak_gib"]
    info = dict(context=context, response_tokens=length, generation_batch=batch,
                generation_peak_gib=generation, backward_peak_gib=train, total_gib=round(total,3),
                reserve_gib=round(total-max(train,generation),3), grad_norm=norm,
                updated=False,policy=initial,gpu=actor.status()["gpu"],torch=torch.__version__,
                worker_sha256=hashlib.sha256(Path("mile/worker.py").read_bytes()).hexdigest(),
                script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                seconds=round(time.monotonic()-start,3))
    print(json.dumps(info,allow_nan=False,indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--context",type=int,default=10240)
    parser.add_argument("--max-new",type=int,default=768)
    parser.add_argument("--batch",type=int,default=6)
    a = parser.parse_args()
    measure(a.context,a.max_new,a.batch)

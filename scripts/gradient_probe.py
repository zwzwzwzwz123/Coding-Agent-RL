"""Read-only first-step gradient probe on the authorized model host. No optimizer step."""
import gzip
import hashlib
import json
from pathlib import Path
import sys
import time

import torch


def measure(actor, items, objective, kl):
    """Use the same LoRA, teacher-forced inputs, and token-weighted loss for every variant."""
    keys = ("full", "noback", "near_only", "duplicate")
    tokens = sum(len(s["output_ids"]) for s in items)
    buffers = {key: [None] * len(actor.params) for key in keys}
    losses = {key: 0. for key in keys}
    assert actor.step == 0 and tokens > 0
    # First update has a zero effective adapter, so reference, old and actor coincide.
    with torch.no_grad():
        old = [actor.logp(s) for s in items]
    for s, prior in zip(items, old, strict=True):
        now = actor.logp(s)
        assert torch.equal(now.detach(), prior)
        for key in keys:
            for p, grad in zip(actor.params, buffers[key], strict=True):
                p.grad = grad
            weight = s["full" if key == "duplicate" else key]
            loss, k3, ratio = objective(now, prior, prior, weight, kl)
            assert torch.all(ratio == 1) and torch.all(k3 == 0)
            summed = loss.sum()
            losses[key] += summed.item()
            (summed / tokens).backward(retain_graph=key != keys[-1])
            buffers[key] = [p.grad for p in actor.params]
        del now, loss, k3, ratio, summed
    for p in actor.params:
        p.grad = None
    output = {}
    vectors = {}
    for key, grads in buffers.items():
        assert all(g is not None for g in grads)
        vec = torch.cat([g.detach().flatten() for g in grads]).double()
        assert torch.isfinite(vec).all()
        vectors[key] = vec
        output[key] = dict(norm=vec.norm().item(), loss=losses[key] / tokens)
    a = vectors["full"]
    for key in keys[1:]:
        b = vectors[key]
        distance = (a-b).norm().item()
        output[key].update(distance=distance, relative_to_full=distance/output["full"]["norm"],
                           cosine=(torch.dot(a, b)/(a.norm()*b.norm())).item())
    return output


def main():
    start = time.monotonic()
    from mile.worker import Actor, clipped_objective, digest
    raw = gzip.decompress(sys.stdin.buffer.read())
    request = json.loads(raw)
    worker = hashlib.sha256(Path("mile/worker.py").read_bytes()).hexdigest()
    assert request["worker_sha256"] == worker
    actor = Actor()
    assert actor.policy == request["policy"] and actor.step == 0
    torch.cuda.reset_peak_memory_stats()
    measured = measure(actor, request["items"], clipped_objective, request["kl"])
    assert actor.step == 0 and digest(actor.state()) == actor.policy and not actor.opt.state
    result = dict(metrics=measured, updated=False, status=actor.status(), seconds=time.monotonic()-start,
                  worker_sha256=worker, input_sha256=hashlib.sha256(raw).hexdigest())
    print(json.dumps(result, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()

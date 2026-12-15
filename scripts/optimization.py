"""Reconcile the PPO loss at ratio one with all retained response tokens."""
from __future__ import annotations

import argparse
import math
from collections import Counter

from audit import ROOT, dump, read, trace
from compare import write_csv


ZERO_TOL = 1e-12


def credit_sign(value):
    """Treat round-off from cancelling the RLOO and immediate potentials as zero."""
    if not math.isfinite(value):
        raise ValueError("Non-finite credit")
    return int(value > ZERO_TOL) - int(value < -ZERO_TOL)


def inspect_update(group, audit, cfg):
    """Use the pre-step identity, without torch or the training loss implementation.

    The logged KL is an input to this check. Later epochs have non-unit ratios
    and are only checked for finiteness and valid ranges.
    """
    steps = [(len(s["output_ids"]), s["advantage"], s["credit"]["backward"])
             for t in group["trajectories"] for s in t["steps"]]
    tokens = sum(n for n, _, _ in steps)
    assert tokens == audit["trained_tokens"] and tokens > 0
    assert len(steps) == audit["turns"]
    assert len(audit["epochs"]) == cfg["epochs"]
    for i, epoch in enumerate(audit["epochs"], 1):
        assert epoch["epoch"] == i and all(math.isfinite(x) for x in epoch.values())
        assert epoch["grad_norm"] > 0 and 0 <= epoch["clipped_fraction"] <= 1
        assert epoch["ratio_mean"] > 0 and epoch["mean_abs_logp_delta"] >= 0
    first = audit["epochs"][0]
    assert first["mean_abs_logp_delta"] == first["clipped_fraction"] == 0
    assert math.isclose(first["ratio_mean"], 1, abs_tol=1e-9)
    actor = -math.fsum(n * a for n,a,_ in steps) / tokens
    kl_term = cfg["kl"] * first["kl"]
    discrepancy = abs(actor + kl_term - first["loss"])
    assert discrepancy < 1e-6, (group["task"], discrepancy)
    affected = [(n,a,b) for n,a,b in steps if credit_sign(b)]
    transitions = [(n,credit_sign(a-b),credit_sign(a)) for n,a,b in affected]
    if cfg["lam"] == 0:
        assert not affected
    return dict(turns=len(steps), tokens=tokens, affected_turns=len(affected),
                affected_tokens=sum(n for n,_,_ in affected),
                flipped_tokens=sum(n for n,old,new in transitions if old*new < 0),
                from_zero_tokens=sum(n for n,old,new in transitions if not old and new),
                to_zero_tokens=sum(n for n,old,new in transitions if old and not new),
                mean_abs_backward=math.fsum(n*abs(b) for n,_,b in steps)/tokens,
                mean_abs_advantage=math.fsum(n*abs(a) for n,a,_ in steps)/tokens,
                actor_loss=actor, kl_term=kl_term, recorded_loss=first["loss"],
                abs_error=discrepancy)


def inspect_run(run):
    src = ROOT/"runs"/run
    dst = ROOT/"results"/run
    dst.mkdir(parents=True, exist_ok=True)
    cfg = read(src/"config.json")
    updates, epochs, contributors = [], [], Counter()
    for entry in read(src/"train.json"):
        if "audit" not in entry:
            continue
        a = entry["audit"]
        g = trace(src/(entry["name"]+".json.gz"))
        assert g["policy"] == a["policy_before"] and a["step"] == len(updates)+1
        stats = inspect_update(g, a, cfg)
        contributors[entry["task"]] += 1
        row = dict(run=run, step=a["step"], task=entry["task"], round=entry["epoch"]+1)
        updates.append(dict(**row, **stats, l2=a["weight_delta_l2"], peak_gib=a["peak_gib"],
                            reload_error=a["max_reload_logp_error"], seconds=a["seconds"]))
        epochs.extend(dict(**row, **epoch) for epoch in a["epochs"])
    assert updates
    total = {k:sum(r[k] for r in updates) for k in
             ("turns","tokens","affected_turns","affected_tokens","flipped_tokens",
              "from_zero_tokens","to_zero_tokens")}
    total["sign_zero_tolerance"] = ZERO_TOL
    for k in ("mean_abs_backward","mean_abs_advantage"):
        total[k] = math.fsum(r[k]*r["tokens"] for r in updates)/total["tokens"]
    total.update(updates=len(updates), optimizer_steps=len(epochs),
                 max_first_loss_error=max(r["abs_error"] for r in updates),
                 max_reload_error=max(r["reload_error"] for r in updates),
                 max_grad_norm=max(e["grad_norm"] for e in epochs),
                 max_clipped_fraction=max(e["clipped_fraction"] for e in epochs),
                 contributing_tasks=len(contributors), updates_by_task=contributors)
    write_csv(dst/"updates.csv", updates)
    write_csv(dst/"optimizer.csv", epochs)
    dump(dst/"optimization.json",total)
    print(run, len(updates), "updates", total["affected_tokens"], "/", total["tokens"],
          "tokens with backward credit, max first loss residual", total["max_first_loss_error"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+")
    for name in parser.parse_args().runs:
        inspect_run(name)

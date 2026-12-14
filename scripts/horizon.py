"""Decompose actual backward credit by lag and by navigation versus verification."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import math

from audit import ROOT, dump, read, trace
from compare import write_csv


def components(steps, lam):
    """Directly sum future increments rather than relying on the upstream recursion."""
    previous = (0.,0.)
    changes = []
    for step in steps:
        credit = step["credit"]
        state = (.05 * credit["nav"], .2 * credit["veri"])
        diff = tuple(x-y for x,y in zip(state,previous))
        assert math.isclose(sum(diff), credit["delta"], abs_tol=1e-8)
        changes.append(diff)
        previous = state
    for i,step in enumerate(steps):
        terms = [(lag,lam*(.9**lag)*dn,lam*(.9**lag)*dv)
                 for lag,(dn,dv) in enumerate(changes[i+1:],1)]
        net = math.fsum(n+v for _,n,v in terms)
        assert math.isclose(net, step["credit"]["backward"],abs_tol=1e-8)
        yield terms


def inspect(run):
    src = ROOT/"runs"/run
    dst = ROOT/"results"/run
    cfg = read(src/"config.json")
    data = defaultdict(Counter)
    overall = Counter()
    records = []
    for entry in read(src/"train.json"):
        if "audit" not in entry:
            continue
        group = trace(src/(entry["name"]+".json.gz"))
        for sample,t in enumerate(group["trajectories"],1):
            steps = t["steps"]
            first_change = next((i for i,s in enumerate(steps) if s["changed"]),len(steps))
            for i,terms in enumerate(components(steps,cfg["lam"])):
                s = steps[i]
                size = len(s["output_ids"])
                nav = math.fsum(n for _,n,v in terms)
                ver = math.fsum(v for _,n,v in terms)
                net = nav+ver
                active = [lag for lag,n,v in terms if abs(n)+abs(v)>1e-12]
                far_ver = math.fsum(v for lag,n,v in terms if lag>=5)
                far = math.fsum(n+v for lag,n,v in terms if lag>=5)
                overall["tokens"] += size
                overall["actions"] += 1
                overall["backward_tokens"] += size * (abs(net)>1e-12)
                overall["lag5_tokens"] += size * (abs(far)>1e-12)
                overall["lag5_verification_tokens"] += size * (abs(far_ver)>1e-12)
                overall["verification_before_first_edit_tokens"] += size*(i<first_change and abs(ver)>1e-12)
                overall["positive_tokens"] += size*(net>1e-12)
                overall["negative_tokens"] += size*(net< -1e-12)
                overall["max_lag"] = max(overall["max_lag"],max(active,default=0))
                overall["net_token_mass_abs"] += size*abs(net)
                for lag,n,v in terms:
                    hist = data[lag]
                    hist["eligible_tokens"] += size
                    hist["nonzero_tokens"] += size*(abs(n+v)>1e-12)
                    hist["abs_nav"] += size*abs(n)
                    hist["abs_ver"] += size*abs(v)
                    hist["abs_combined"] += size*abs(n+v)
                    hist["signed_sum"] += size*(n+v)
                records.append(dict(group=entry["name"],sample=sample,turn=i+1,tool=s["tool"],tokens=size,
                                    before_edit=int(i<first_change),solved=int(t["solved"]),nav=nav,ver=ver,
                                    backward=net,lag5_plus=far,max_lag=max(active,default=0)))
    assert overall["tokens"] > 0
    assert overall["backward_tokens"] == overall["positive_tokens"]+overall["negative_tokens"]
    mass = sum(v["abs_combined"] for v in data.values())
    long = sum(v["abs_combined"] for k,v in data.items() if k>=5)
    overall["sum_absolute_lag_mass"] = mass
    overall["lag5_absolute_mass_fraction"] = long/mass if mass else None
    if cfg["lam"]==0:
        assert mass==0 and not overall["backward_tokens"]
    expected = read(dst/"optimization.json")
    assert overall["tokens"] == expected["tokens"]
    assert overall["backward_tokens"] == expected["affected_tokens"]
    write_csv(dst/"credit-actions.csv",records)
    write_csv(dst/"credit-lags.csv",[dict(lag=k,**v) for k,v in sorted(data.items())])
    dump(dst/"credit-horizon.json",dict(overall))
    print(run,overall["backward_tokens"],"credited tokens,",overall["lag5_tokens"],
          "with net credit at lag >= 5, longest lag",overall["max_lag"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("runs",nargs="+")
    for run in p.parse_args().runs:
        inspect(run)

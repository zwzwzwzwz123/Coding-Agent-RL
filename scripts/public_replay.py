"""Rebuild public dialogues without any access to private task fields in the acting agent."""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import sys

from audit import ROOT, read, trace
from compare import write_csv

sys.path.insert(0,str(ROOT))
from mile.agent import Agent, load_task, strip_test_timing, strip_repr_address
from mile.guided import GuidedAgent
from mile.focused import FocusedAgent
from mile.prepare import save

INTERFACES = {"original":Agent, "guided":GuidedAgent, "focused":FocusedAgent}
FIELDS = ("instance_id","repo","base_commit","problem_statement")


def hash_text(text):
    return hashlib.sha256(text.encode()).hexdigest()


def rebuild(t, cfg, phase, index):
    raw = load_task(t["task"])
    public = {k:raw[k] for k in FIELDS}
    cls = INTERFACES[cfg.get("scaffold","original")]
    actor = cls(public, turns=cfg["turns"], train=False)
    actor.stable_repr = cfg.get("stable_repr", False)
    actor.stable_test_timings = (cfg.get("stable_test_timings",False)
                                 or phase=="train" and cfg.get("stable_train_timings",False))
    results = Counter()
    exceptions = []
    try:
        msgs = t["messages"]
        assert actor.messages == msgs[:2], (t["task"],"initial prompt")
        for i, step in enumerate(t["steps"],1):
            actor.consume({"text":step["text"],"truncated":step["truncated"]})
            now = actor.steps[-1]
            assert "probe" not in now and "credit" not in now
            for field in ("tool","ok","valid","before","after","changed","exposures"):
                assert json.loads(json.dumps(now[field]))==step[field],(t["task"],index,i,field)
            assert actor.messages[-2]==msgs[2*i]
            calculated = actor.messages[-1]["content"]
            expected = msgs[2*i+1]["content"]
            assert expected.startswith(step["observation"])
            assert calculated[len(now["observation"]):]==expected[len(step["observation"]):]
            results["turns"]+=1
            results["edits"]+=int(bool(now["changed"]))
            is_public = now["tool"]=="execute_bash" and now["ok"]
            results["public_runs"]+=int(is_public)
            if calculated==expected:
                results["exact"]+=1
            else:
                assert is_public, (t["task"],index,i,"Unexpected public text mismatch")
                if strip_test_timing(now["observation"])==strip_test_timing(step["observation"]):
                    results["footer_only"]+=1
                elif strip_repr_address(strip_test_timing(now["observation"])) == strip_repr_address(
                        strip_test_timing(step["observation"])):
                    results["address_or_footer"]+=1
                else:
                    results["other_public_variation"]+=1
                    exceptions.append(dict(sample=index,turn=i,
                        original_hash=hash_text(step["observation"]),replay_hash=hash_text(now["observation"]),
                        original_exit=step["observation"].splitlines()[0],
                        replay_exit=now["observation"].splitlines()[0]))
        assert actor.state==t["state"] and len(actor.messages)==len(msgs)
    finally:
        actor.close()
    return results, exceptions


def inspect(name, phase, workers):
    src = ROOT/"runs"/name
    cfg = read(src/"config.json")
    groups = read(src/(phase+".json"))
    dest = ROOT/"results"/name
    dest.mkdir(parents=True,exist_ok=True)
    table, total, differences = [],Counter(),[]
    with ThreadPoolExecutor(workers) as pool:
        for r in groups:
            if "environment_error" in r:
                continue
            g = trace(src/(r["name"]+".json.gz"))
            rows = list(pool.map(lambda it:rebuild(it[1],cfg,phase,it[0]),enumerate(g["trajectories"],1)))
            stats = Counter()
            for counts, changes in rows:
                stats.update(counts)
                differences.extend(dict(group=r["name"],**item) for item in changes)
            stats["attempts"] = len(rows)
            assert stats["turns"]==g["summary"]["turns"]==sum(stats[k] for k in
                ("exact","footer_only","address_or_footer","other_public_variation"))
            total.update(stats)
            table.append(dict(group=r["name"],**{k:stats[k] for k in
                 ("attempts","turns","edits","public_runs","exact","footer_only","address_or_footer","other_public_variation")}))
    assert table
    write_csv(dest/(phase+"-visible.csv"),table)
    save(dest/(phase+"-visible.json"),dict(public_fields=FIELDS,groups=len(table),totals=total,differences=differences))
    print(name,phase,dict(total),flush=True)


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("phases",nargs="+")
    parser.add_argument("--workers",type=int,default=2)
    a=parser.parse_args()
    for phase in a.phases:
        inspect(a.run,phase,a.workers)

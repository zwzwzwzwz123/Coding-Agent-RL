"""Recheck v2 evidence and replay reference edits limited to the actual agent tools."""
from v2_local import activate, STORE, PLANS, OUT, read, sha256, lock
import pool_proof as proof
from v2_profile import profile
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor
import argparse

PROOF=STORE/"proofs"

def strict():
    found=set()
    for f in sorted((OUT/"runs").glob("*.json")):
        label=f.stem
        batch=read(f)
        path=PLANS/f.name
        assert batch["plan"]==sha256(path)
        plan=read(path)
        assert batch["environment"]==plan["environment"]
        for row in plan["rows"]:
            t=row["id"]
            folder=STORE/label
            record=folder/"summary"/(t+".json")
            if record.exists() and read(record)["status"]=="strict":
                assert t not in found,t
                found.add(t)
                paths=[folder/sub/(t+".json") for sub in ("first","recheck")]
                assert [sha256(p) for p in paths]==read(record)["records"]
                yield t,label,plan["environment"],paths

def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    activate()
    proof.PROOF=PROOF
    parser=argparse.ArgumentParser()
    parser.add_argument("--workers",type=int,choices=(1,2,3),default=2)
    args=parser.parse_args()
    groups=defaultdict(list)
    counts=Counter()
    with lock("proof-v2"):
        for item in strict():
            groups[item[2]].append(item)
        for env,items in groups.items():
            with profile(env),ThreadPoolExecutor(args.workers) as pool:
                counts.update(pool.map(proof.examine,items))
        print(counts)
if __name__=="__main__":
    main()

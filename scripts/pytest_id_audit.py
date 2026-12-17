"""Re-check ambiguous upstream pytest identities without changing test commands or targets."""
from __future__ import annotations

import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
import hashlib
from pathlib import Path
import tempfile

from mile import sandbox
from pool_local import ROOT, read, write_once
from v2_controller import enter, FINAL


def suspect(test):
    return test.count("[") != test.count("]")


def probe(pair):
    r, out = pair
    raw = read(ROOT/r["inputs"][0]["path"])
    f, p = raw["FAIL_TO_PASS"], raw["PASS_TO_PASS"]
    if not any(suspect(t) for t in f+p):
        return
    results = {}
    with enter(r):
        for phase in ("base", "gold", "reset"):
            with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as tmp:
                repo = Path(tmp)
                sandbox.unpack(raw, repo)
                if phase == "gold":
                    sandbox.apply_patch(repo, raw["patch"])
                sandbox.apply_patch(repo, raw["test_patch"])
                rc, log, _ = sandbox.run_tests(repo, sandbox.test_args(raw))
            lines = defaultdict(list)
            for line in log.splitlines():
                line = sandbox.grader.ANSI_ESCAPE_RE.sub("", line)
                a = line.split()
                if (len(a)>1 and a[0] in sandbox.grader.STATUSES and
                        line.startswith(a[0]) and a[1] in f+p):
                    lines[a[1]].append(line)
            expected = {k:"PASSED" if k in p or phase=="gold" else "FAILED" for k in f+p}
            observed = sandbox.grader.parse_log_pytest(log)
            assert rc==int(phase!="gold") and all(observed.get(k)==v for k,v in expected.items())
            assert set(lines)==set(f+p)
            d = {k:v for k,v in lines.items() if len(v)>1}
            print(r["task"],phase,rc,"f",[(k.split("::")[-1],len(v),sum(l.startswith("FAILED") for l in v))
                    for k,v in d.items() if k in f],"p",sum(k in p for k in d),flush=True)
            results[phase]=dict(rc=rc,lines=lines,sha256=hashlib.sha256(log.encode()).hexdigest())
        write_once(out/(r["task"]+".json"),results)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    args = parser.parse_args()
    assert __debug__
    rows = [r for r in read(FINAL/"manifest.json") if r["decision"]=="selected"]
    with ProcessPoolExecutor(2) as workers:
        list(workers.map(probe,[(r,args.out) for r in rows]))

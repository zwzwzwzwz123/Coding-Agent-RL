"""Inspect failure logs in the existing namespace. No qualification record is created."""
import sys,tempfile
from pathlib import Path
from mile import sandbox
from v2_local import ROOT,read
from v2_profile import profile

env=sys.argv[1]
with profile(env if env.startswith("swe-mile-next") else "swe-mile-next-v2-"+env):
    for name in sys.argv[2:]:
        gold=name.startswith("+")
        name=name.lstrip("+")
        f,=list((ROOT/"data/raw").glob("*"+name+".json"))
        raw=read(f)
        with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as tmp:
            repo=Path(tmp)/"repo"
            repo.mkdir()
            sandbox.unpack(raw,repo)
            if gold:
                sandbox.apply_patch(repo,raw["patch"])
            sandbox.apply_patch(repo,raw["test_patch"])
            cmd=sandbox.test_args(raw)
            rc, out, seconds=sandbox.run_tests(repo,cmd)
            print(f.stem,rc,round(seconds,2))
            for line in [l for l in out.splitlines() if "Error:" in l or "Exception:" in l or "Read-only" in l or "SKIPPED [" in l or l.startswith(("FAILED","ERROR "))][:9]:
                print(line[:330])
            print(out[-380:])

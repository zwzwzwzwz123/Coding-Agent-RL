"""Verify environment provenance and bind the actual runtime used in the namespace."""
import platform,sys
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from v2_local import ROOT,V1,OUT,OLD,BASE,CACHE,read,sha256,write_once,lock
from pool_fingerprint import tree
from next_dep_repair import installed_packages

FP=OUT/"fingerprints"
def dep_path(env):
    if env==BASE:
        return OLD/"b-dependencies.json"
    if env.startswith(BASE+"-repair-"):
        return OLD/"dependency-repair"/(env[len(BASE+"-repair-"):]+"-environment.json")
    return (OUT if env.startswith(BASE+"-v2-") else V1.parent)/"env"/(env+".json")

def fingerprint(name):
    files={}
    def bind(path,expected=None):
        actual=sha256(path)
        if expected and actual!=expected:raise ValueError(f"Checksum drift {path}")
        files[path.relative_to(ROOT).as_posix()]=actual
    base=CACHE/name
    versions=dep_path(name)
    meta=read(versions)
    assert installed_packages(base/"deps")==meta.get("packages",meta),name
    key=name
    seen=set()
    while True:
        if key in seen:raise ValueError("Parent cycle")
        seen.add(key)
        bind(dep_path(key))
        if key==BASE or key.startswith(BASE+"-repair-"):break
        path=dep_path(key).with_name(key+"-wheels.json")
        bind(path)
        record=read(path)
        for filename,h in record["wheels"].items():
            bind(ROOT/"artifacts/pool-local/wheels"/filename,h)
        for source in record.get("sources",{}).values():
            bind(ROOT/source["path"],source["sha256"])
        for file,h in record.get("deb",{}).items():
            bind(ROOT/"artifacts/pool-v2/deb"/file,h)
        key=record["parent"]
        if sha256(dep_path(key))!=record["parent_sha256"]:raise ValueError("Parent version mismatch")
    flags=OUT/"profiles"/(name+".json")
    profile=read(flags) if flags.exists() else {}
    if flags.exists():bind(flags)
    python=platform.python_version()
    executable=Path("/usr/bin/python3")
    runtime=None
    if profile.get("python38") or profile.get("python39"):
        version="38" if profile.get("python38") else "39"
        path=OUT/f"runtime{version}.json"
        bind(path)
        info=read(path)
        root=CACHE/info["path"]
        python="3.8.2" if version=="38" else "3.9.2"
        executable=root/"bin"/("python"+python[:3])
        assert sha256(executable)==info["interpreter"]
        if version=="39":
            for pkg in info["packages"].values():
                bind(ROOT/"artifacts/pool-v2/deb"/Path(pkg["Filename"]).name,pkg["SHA256"])
        else:
            for file,h in info["packages"].items():
                bind(ROOT/"artifacts/pool-v2/deb"/file,h)
        runtime=tree(root)
    deps=tree(base/"deps")
    ref=V1.parent/"fingerprints"/(name+".json")
    if ref.exists():
        bind(ref)
        assert read(ref)["deps"]==deps, "Legacy dependency tree changed"
    return dict(name=name,host_python=platform.python_version(),python=python,
                interpreter=sha256(executable),machine=platform.machine(),runtime=runtime,files=files,
                deps=deps,bwrap=sha256(base/"usr/bin/bwrap"),flags=profile)

def check(name,deep=False,build=False):
    path=FP/(name+".json")
    if build and not path.exists():
        write_once(path,fingerprint(name))
    else:
        rec=read(path)
        if deep:
            assert fingerprint(name)==rec,name
        else:
            assert rec["bwrap"]==sha256(CACHE/name/"usr/bin/bwrap")
            for k,h in rec["files"].items():
                if k.startswith("results/"):assert sha256(ROOT/k)==h,k
    print("profile",name,flush=True)

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Assertions required")
    from v2_proof import strict
    envs=set(r["environment"] for r in read(V1/"manifest.json"))|{r[2] for r in strict()}
    with lock("v2-fingerprint"),ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda n:check(n,deep="--deep" in sys.argv,build=True),sorted(envs)))
    print("total",len(envs))

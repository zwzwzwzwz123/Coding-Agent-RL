"""Build a separate read-only profile with conflicting packages omitted during copy."""
import argparse, tempfile, shutil, re, sys, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from v2_local import ROOT, OUT, V1, OLD, BASE, CACHE, activate, sha256, lock, read, write_once
import tarfile
activate()
from pool_env import download, installed_packages


def pure_sources(folder, names):
    # No build hooks. Only the package modules listed by the original distribution.
    for spec in names:
        package,version=spec.split("==")
        assert spec in {"codemod==1.0.0","py010parser==0.1.18","intervaltree==3.1.0","promise==2.3"}
        key=package+"-"+version
        dist=read(OUT/"distributions"/(key+".tar.gz.json"))
        source=ROOT/dist["path"]
        assert sha256(source)==dist["sha256"]
        with tarfile.open(source) as archive:
            for entry in archive:
                if not entry.isfile() or not entry.name.startswith(key+"/"+package+"/"):
                    continue
                parts=entry.name.split("/")[1:]
                if not entry.name.endswith(".py"): continue
                assert all(re.fullmatch(r"[a-zA-Z_0-9]+",v) for v in parts[:-1])
                assert re.fullmatch(r"[a-zA-Z_0-9]+[.]py",parts[-1])
                target=folder.joinpath(*parts)
                target.parent.mkdir(parents=True,exist_ok=True)
                with target.open("xb") as fp:
                    fp.write(archive.extractfile(entry).read())
        assert (folder/package/"__init__.py").is_file()
        info=folder/(key+".dist-info")
        info.mkdir()
        (info/"METADATA").write_text(f"Metadata-Version: 2.1\nName: {package}\nVersion: {version}\n")

def build(name, parent, specs, remove, flags, pure=()):
    assert re.fullmatch("swe-mile-next-v2-[a-z0-9-]+",name)
    assert re.fullmatch("swe-mile-next[-a-z0-9]*",parent)
    assert all(re.fullmatch(r"[\w.-]+==[\w.]+",s) for s in specs)
    assert all(re.fullmatch(r"[a-z0-9.-]+",n) and not n.startswith(".") for n in remove)
    src=CACHE/parent
    target=CACHE/name
    path=OLD/"b-dependencies.json" if parent==BASE else OUT/"env"/(parent+".json")
    if not path.exists():
        write_once(path,read(V1.parent/"env"/path.name))
    expected=installed_packages(src/"deps")
    assert expected==read(path)
    skip=set()
    for key in remove:
        expected.pop(key)
        dirs=[d for d in (src/"deps").glob("*.dist-info") if d.name.lower().split("-")[0].replace("_","-")==key]
        assert len(dirs)==1,dirs
        folder=dirs[0]
        skip.add(folder.name)
        for line in (folder/"RECORD").read_text().splitlines():
            top=line.split(",")[0].split("/")[0]
            if top not in {".","..","bin",""} and (src/"deps"/top).exists():
                skip.add(top)
    for spec in list(specs)+list(pure):
        key,ver=spec.split("==")
        key=key.lower().replace("_","-")
        assert key not in expected, key
        expected[key]=ver
    with lock(name),ThreadPoolExecutor(3) as workers:
        wheels=list(workers.map(download,sorted(specs)))
        record=dict(parent=parent,parent_sha256=sha256(path),pins=sorted(specs),
                    wheels={p.name:sha256(p) for p in wheels},remove=sorted(remove),omitted=sorted(skip))
        if pure:
            record["sources"]={v:read(OUT/"distributions"/(v.replace("==","-")+".tar.gz.json")) for v in pure}
        write_once(OUT/"env"/(name+"-wheels.json"),record)
        if not target.exists():
            with tempfile.TemporaryDirectory(dir=CACHE,prefix="variant-") as tmp:
                env=Path(tmp)/"env"
                shutil.copytree(src/"deps",env/"deps",ignore=lambda d,n:skip if Path(d)==src/"deps" else set())
                shutil.copytree(src/"usr",env/"usr")
                if wheels:
                    tmpdir=Path(tmp)/"new"
                    subprocess.run([sys.executable,"-m","pip","--disable-pip-version-check","install","--no-deps",
                                    "--no-compile","--no-index","--only-binary=:all:","-t",str(tmpdir),
                                    *map(str,wheels)],check=True,timeout=180)
                    for f in tmpdir.rglob("*"):
                        if f.is_file():
                            to=env/"deps"/f.relative_to(tmpdir)
                            if to.exists() and sha256(to)!=sha256(f):
                                raise ValueError(f"Unexpected collision: {to}")
                            to.parent.mkdir(parents=True,exist_ok=True)
                            shutil.copyfile(f,to)
                pure_sources(env/"deps",pure)
                got=installed_packages(env/"deps")
                assert got==expected,set(got.items())^set(expected.items())
                env.rename(target)
        assert installed_packages(target/"deps")==expected
        if flags:
            write_once(OUT/"profiles"/(name+".json"),flags)
        write_once(OUT/"env"/(name+".json"),expected)
        print("ready",name,len(expected),flush=True)


if __name__=="__main__":
    import json
    if not __debug__:
        raise RuntimeError("Use assertions")
    parser=argparse.ArgumentParser()
    parser.add_argument("label")
    parser.add_argument("--parent",default=BASE)
    parser.add_argument("--spec",nargs="*",default=[])
    parser.add_argument("--remove",nargs="*",default=[])
    parser.add_argument("--pure",nargs="*",default=[])
    parser.add_argument("--flags",default="{}")
    args=parser.parse_args()
    build(BASE+"-v2-"+args.label,args.parent,args.spec,args.remove,json.loads(args.flags),args.pure)

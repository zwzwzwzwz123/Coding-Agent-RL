"""Build append-only local test environments from explicitly pinned binary wheels."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from packaging.utils import parse_wheel_filename, canonicalize_name
from packaging.version import Version
from next_dep_repair import installed_packages
from pool_local import OUT, ROOT, OLD, read, write_once, sha256, lock

WHEELS = ROOT / "artifacts/pool-local/wheels"
BASE = Path.home()/".local/share/swe-mile-next"


def download(spec):
    name, ver = spec.split("==")
    key = canonicalize_name(name)
    def matches():
        result = []
        for path in WHEELS.glob("*.whl"):
            n, v, _, _ = parse_wheel_filename(path.name)
            if n == key and v == Version(ver):
                result.append(path)
        return result
    with lock("wheel-"+key):
        if not matches():
            with tempfile.TemporaryDirectory(dir=WHEELS) as tmp:
                subprocess.run([sys.executable,"-m","pip","--disable-pip-version-check","--no-input",
                                "download","--only-binary=:all:","--timeout","15","--retries","2",
                                "--no-deps","-d",tmp,spec],check=True,timeout=120)
                (wheel,) = Path(tmp).glob("*.whl")
                os.link(wheel,WHEELS/wheel.name)
        (wheel,) = matches()
        return wheel


def main():
    a=argparse.ArgumentParser()
    a.add_argument("name")
    a.add_argument("--parent", default="swe-mile-next")
    a.add_argument("--spec",nargs="+",required=True)
    args=a.parse_args()
    if (not re.fullmatch("swe-mile-next-[a-z0-9-]+",args.name)
            or not re.fullmatch("swe-mile-next[-a-z0-9]*",args.parent)
            or not all(re.fullmatch(r"[\w.-]+==[\w.]+",s) for s in args.spec)):
        raise ValueError("Use exact pins and separate names")
    src=BASE.parent/args.parent
    dest=BASE.parent/args.name
    current=installed_packages(src/"deps")
    parent=OLD/"b-dependencies.json" if src==BASE else OUT/"env"/(args.parent+".json")
    if read(parent)!=current:
        raise ValueError("Parent environment mismatch")
    extra={canonicalize_name(s.split("==")[0]):s.split("==")[1] for s in args.spec}
    if set(extra)&set(current) or len(extra)!=len(args.spec):
        raise ValueError("Conflicting package names")
    WHEELS.mkdir(parents=True,exist_ok=True)
    with lock(args.name), ThreadPoolExecutor(4) as pool:
        wheels=list(pool.map(download,sorted(args.spec)))
        record=dict(parent=args.parent,parent_sha256=sha256(parent),pins=sorted(args.spec),
                    wheels={p.name:sha256(p) for p in wheels})
        write_once(OUT/"env"/(args.name+"-wheels.json"),record)
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=dest.parent,prefix="pool-build-") as tmp:
                temp=Path(tmp)/"env"
                shutil.copytree(src/"deps",temp/"deps")
                shutil.copytree(src/"usr",temp/"usr")
                overlay=Path(tmp)/"overlay"
                subprocess.run([sys.executable,"-m","pip","--disable-pip-version-check","install","--no-deps",
                                "--no-compile","--no-index","--only-binary=:all:","-t",str(overlay),
                                *map(str,wheels)],check=True,timeout=180)
                for path in overlay.rglob("*"):
                    if path.is_file():
                        target=temp/"deps"/path.relative_to(overlay)
                        if target.exists() and sha256(target)!=sha256(path):
                            raise RuntimeError(f"Overlay would replace {target}")
                        target.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copyfile(path,target)
                if installed_packages(temp/"deps")!=dict(current,**extra):
                    raise RuntimeError("Installed distributions mismatch")
                temp.rename(dest)
        packages=installed_packages(dest/"deps")
        if packages!=dict(current,**extra):
            raise RuntimeError("Environment mismatch")
        write_once(OUT/"env"/(args.name+".json"), packages)
        print(args.name,len(packages),flush=True)


if __name__=="__main__":
    main()

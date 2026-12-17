"""Reproducible non-system extracts. Never invoke apt install, maintainer scripts or root."""
from v2_local import ROOT,OUT,CACHE,BASE,OLD,read,write_once,sha256,lock,activate
from pathlib import Path
import os,sys,shutil,subprocess,lzma,tempfile,re
from concurrent.futures import ThreadPoolExecutor
from next_dep_repair import installed_packages

activate()
DEBS=ROOT/"artifacts/pool-v2/deb"
RELEASE="7917d4598768bfc4a25776eb0f6bf2f7d1f13301c2dc1e16467ef170dd752d40"
INDEX="1c3405444297ead864711c18e64bce4810db63b48340a2f9d81182d9f235ad71"
PY="python3.9-minimal libpython3.9-minimal libpython3.9-stdlib libssl1.1 libffi7 libmpdec3".split()
NET="python3-netifaces_0.11.0-1build2_amd64.deb"
NETHASH="16b1b3c4bd161843fe4c823a4f3064f5e8b11d58227f2a033790bccdb5752335"

def acquire(record):
    dest=DEBS/Path(record["Filename"]).name
    h=record["SHA256"]
    with lock("deb-"+record["Package"]):
        if not dest.exists():
            tmp=dest.with_suffix(".partial")
            subprocess.run(["curl","--proto","=https","-fSs","--max-time","250","--retry","2","--connect-timeout","18","-C","-",
                            "-o",str(tmp),"https://deb.debian.org/debian/"+record["Filename"]],check=True,timeout=775)
            assert sha256(tmp)==h
            os.link(tmp,dest)
            tmp.unlink()
        assert sha256(dest)==h
    print("verified",dest.name,flush=True)

def debian(names):
    assert sha256(DEBS/"InRelease")==RELEASE
    assert sha256(DEBS/"Packages.xz")==INDEX and INDEX in (DEBS/"InRelease").read_text()
    key=DEBS/"debian-archive-keyring.gpg"
    assert sha256(key)=="a75b59c2c00e3e84dc5c37cf2a459702bd8e0f990d09bf4c3acb6dd2953a3998"
    checks=subprocess.run(["gpgv","--keyring",str(key),"--status-fd","1",str(DEBS/"InRelease")],capture_output=True,text=True)
    for fp in ("A7236886F3CCCAAD148A27F80E98404D386FA1D9","A4285295FC7B1A81600062A9605C66F00D6C9793"):
        assert "VALIDSIG "+fp in checks.stdout
    records={}
    for section in lzma.open(DEBS/"Packages.xz","rt").read().split("\n\n"):
        pkg=section.partition("\n")[0].removeprefix("Package: ")
        if pkg in names:
            records[pkg]=dict(line.split(": ",1) for line in section.splitlines()
                              if line.startswith(("Package: ","Version: ","Filename: ","SHA256: ")))
    assert set(records)==set(names)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(acquire,records.values()))
    return records

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    records=debian(sys.argv[1:] or PY)
    for p,v in records.items():
        write_once(OUT/"distributions"/(p+".deb.json"),v)

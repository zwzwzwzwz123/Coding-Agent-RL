"""Cache exact PyPI artifacts. No sdist is imported, installed or built here."""
from pathlib import Path
import hashlib, re, urllib.request, os, sys, subprocess, urllib.parse
from v2_local import ROOT, OUT, write_once

def fetch(name,filename):
    assert re.fullmatch(r"[a-z0-9-]+",name)
    assert re.fullmatch(r"[\w.-]+\.(whl|tar\.gz|zip)",filename)
    dest=ROOT/("artifacts/pool-local/wheels" if filename.endswith(".whl") else "artifacts/pool-v2/sources")/filename
    dest.parent.mkdir(exist_ok=True,parents=True)
    index="https://pypi.org/simple/"+name+"/"
    import gzip
    with urllib.request.urlopen(urllib.request.Request(index,headers={"Accept-Encoding":"gzip"}),timeout=90) as resp:
        content=resp.read()
        page=(gzip.decompress(content) if resp.getheader("Content-Encoding")=="gzip" else content).decode()
    url,=[u for u in re.findall(r'href="([^"]+)"',page) if urllib.parse.urlparse(u).path.endswith("/"+filename)]
    assert url.startswith("https://files.pythonhosted.org/")
    h=re.search("#sha256=([a-f0-9]{64})$",url)[1]
    work=ROOT/"artifacts/pool-v2/partial"
    work.mkdir(exist_ok=True,parents=True)
    temp=work/(filename+".part")
    if not dest.is_file():
        for trial in range(4):
            if temp.exists() and hashlib.sha256(temp.read_bytes()).hexdigest()==h:
                break
            cmd=["curl","--proto","=https","-fsS","--connect-timeout","15","--max-time","260",
                 "--speed-limit","1000","--speed-time","40","--max-filesize","140000000","-C","-",
                 "-o",str(temp),url.split("#")[0]]
            p=subprocess.run(cmd,timeout=275)
            print(filename,trial,p.returncode,temp.stat().st_size if temp.exists() else 0,flush=True)
            if p.returncode==0:
                break
        assert hashlib.sha256(temp.read_bytes()).hexdigest()==h
        os.link(temp,dest)
        temp.unlink()
    assert hashlib.sha256(dest.read_bytes()).hexdigest()==h
    write_once(OUT/"distributions"/(filename+".json"),dict(package=name,url=url,path=dest.relative_to(ROOT).as_posix(),sha256=h))
    print("verified",filename,h,flush=True)

if __name__=="__main__":
    if not __debug__: raise RuntimeError("Do not run with -O")
    fetch(*sys.argv[1:])

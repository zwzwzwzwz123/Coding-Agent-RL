"""Use the signed Ubuntu Focal release index to prepare a read-only legacy test interpreter."""
from v2_debs import *
BASEURL="https://archive.ubuntu.com/ubuntu/"
DIR=DEBS/"focal"
DIR.mkdir(parents=True,exist_ok=True)

def fetch(path,dest,sha=None):
    tmp=dest.with_name(dest.name+".part")
    if not dest.exists():
        subprocess.run(["curl","-fsS","--proto","=https","--max-time","300","--retry","1","--connect-timeout","25",
                        "-C","-","-o",str(tmp),BASEURL+path],check=True,timeout=675)
        if sha: assert sha256(tmp)==sha
        os.link(tmp,dest)
        tmp.unlink()
    if sha: assert sha256(dest)==sha
    print(dest.name,sha256(dest),flush=True)

def index():
    release=DIR/"InRelease"
    fetch("dists/focal/InRelease",release)
    subprocess.run(["gpgv","--keyring","/usr/share/keyrings/ubuntu-archive-keyring.gpg",str(release)],check=True)
    indexes=[]
    for kind in ("main","universe"):
        path=f"{kind}/binary-amd64/Packages.xz"
        h,=[l.split()[0] for l in release.read_text().splitlines()
            if l.endswith(" "+path) and len(l.split()[0])==64]
        dest=DIR/(kind+".xz")
        fetch("dists/focal/"+path,dest,h)
        indexes.append(dest)
    return indexes

def packages(names):
    records={}
    for file in index():
        for s in lzma.open(file,"rt").read().split("\n\n"):
            name=s.split("\n",1)[0].removeprefix("Package: ")
            if name not in names:continue
            records[name]=dict(l.split(": ",1) for l in s.splitlines()
                               if l.startswith(("Package: ","SHA256: ","Version: ","Filename: ","Depends: ")))
    if set(names)-set(records): raise ValueError(set(names)-set(records))
    def get(rec):
        fetch(rec["Filename"],DIR/Path(rec["Filename"]).name,rec["SHA256"])
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(get,records.values()))
    for n,rec in records.items():
        write_once(OUT/"distributions"/(n+".focal.json"),rec)
    return records

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    packages(sys.argv[1:])

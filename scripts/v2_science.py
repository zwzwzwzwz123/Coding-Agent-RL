"""Construct Python 3.9 optional compatibility dependencies from verified Debian archives."""
from v2_debs import *

CORE="python3-regex python3-pyrsistent python3-yaml python3-markupsafe python3-decorator python3-nose python3-chardet".split()
SCI="python3-numpy python3-pandas python3-pandas-lib libblas3 liblapack3 libgfortran5".split()
def assemble(code,components):
    parent=BASE+"-v2-py39"
    src=CACHE/parent
    target=BASE+"-v2-"+code
    path=OUT/"env"/(parent+".json")
    assert installed_packages(src/"deps")==read(path)
    with lock(target),tempfile.TemporaryDirectory(dir=CACHE,prefix="deb-build-") as tmp:
        root=Path(tmp)
        dest=CACHE/target
        info={}
        env=root/"env"
        shutil.copytree(src,env,ignore=lambda d,files:set(files)-{"usr","deps"} if Path(d)==src else set())
        deps=env/"deps"
        for p in components:
            rec=read(OUT/"distributions"/(p+".deb.json"))
            f=DEBS/Path(rec["Filename"]).name
            assert sha256(f)==rec["SHA256"]
            info[f.name]=rec["SHA256"]
            subprocess.run(["dpkg-deb","-x",str(f),str(root/"deb")],check=True)
        usr=root/"deb/usr/lib"
        for p in (usr/"python3/dist-packages").iterdir():
            assert not (deps/p.name).exists(),p.name
            if p.is_dir():
                shutil.copytree(p,deps/p.name,ignore=lambda d,files:[n for n in files if (Path(d)/n).is_symlink()])
            elif p.is_file() and not p.is_symlink():
                shutil.copyfile(p,deps/p.name)
        if "libblas3" in components:
            libs=deps/"_runtime_lib"
            libs.mkdir()
            for p in ("blas/libblas.so.3","lapack/liblapack.so.3","libgfortran.so.5"):
                shutil.copyfile(usr/"x86_64-linux-gnu"/p,libs/Path(p).name)
        versions=installed_packages(deps)
        if not dest.exists():env.rename(dest)
        assert installed_packages(dest/"deps")==versions
        write_once(OUT/"env"/(target+"-wheels.json"),dict(parent=parent,parent_sha256=sha256(path),wheels={},pins=[],deb=info))
        write_once(OUT/"profiles"/(target+".json"),{"python39":True,"scratch-root":True})
        write_once(OUT/"env"/(target+".json"),versions)
        print(target,len(versions),dict(set(versions.items())-set(read(path).items())))
if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    assemble("leg39",CORE)
    assemble("sci39",CORE+SCI)

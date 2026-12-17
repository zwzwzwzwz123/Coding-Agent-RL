"""Build a separate Python 3.8 profile for APIs removed before Python 3.9."""
from v2_focal import *
from v2_science import CORE, SCI

MIN="python3.8-minimal libpython3.8-minimal libpython3.8-stdlib libssl1.1 libffi7 libmpdec2".split()
PURE="python3-decorator python3-nose python3-chardet libblas3 liblapack3 libgfortran5".split()
def build():
    focal=[p for p in MIN+CORE+SCI if p not in PURE]
    packages(focal)
    parent=BASE+"-v2-py39"
    name=BASE+"-v2-sci38"
    src=CACHE/parent
    target=CACHE/name
    runtime=CACHE/"swe-mile-runtime-38"
    meta=OUT/"env"/(parent+".json")
    assert installed_packages(src/"deps")==read(meta)
    with lock(name),tempfile.TemporaryDirectory(dir=CACHE,prefix="focal-") as tmp:
        temp=Path(tmp)
        extracted=temp/"debs"
        records={}
        for n in focal+PURE:
            suffix=".focal.json" if n in focal else ".deb.json"
            record=read(OUT/"distributions"/(n+suffix))
            file=(DIR if n in focal else DEBS)/Path(record["Filename"]).name
            records[file.relative_to(DEBS).as_posix()]=record["SHA256"]
            assert sha256(file)==record["SHA256"]
            subprocess.run(["dpkg-deb","-x",str(file),str(extracted)],check=True)
        usr=extracted/"usr"
        libs=usr/"lib/x86_64-linux-gnu"
        def omit_links(folder,files):
            return [f for f in files if (Path(folder)/f).is_symlink()]
        if not runtime.exists():
            root=temp/"runtime"
            (root/"bin").mkdir(parents=True)
            shutil.copy(usr/"bin/python3.8",root/"bin/python3.8")
            shutil.copytree(usr/"lib/python3.8",root/"lib/python3.8",ignore=omit_links)
            for lib in ("libssl.so.1.1","libcrypto.so.1.1","libffi.so.7","libmpdec.so.2"):
                shutil.copyfile(libs/lib,root/"lib"/lib)
            root.rename(runtime)
        env=temp/"env"
        shutil.copytree(src/"deps",env/"deps")
        shutil.copytree(src/"usr",env/"usr")
        for p in (usr/"lib/python3/dist-packages").iterdir():
            to=env/"deps"/p.name
            assert not to.exists()
            if p.is_dir():shutil.copytree(p,to,ignore=omit_links)
            elif not p.is_symlink():shutil.copyfile(p,to)
        libdir=env/"deps/_runtime_lib"
        libdir.mkdir()
        for lib in ("blas/libblas.so.3","lapack/liblapack.so.3","libgfortran.so.5"):
            shutil.copyfile(libs/lib,libdir/Path(lib).name)
        versions=installed_packages(env/"deps")
        if not target.exists():env.rename(target)
        assert installed_packages(target/"deps")==versions
        subprocess.run([runtime/"bin/python3.8","-B","-S","-c",
                        "import sys,ctypes,ssl,decimal;print(sys.version); assert sys.version_info[:3]==(3,8,2)"],
                       env=dict(PYTHONHOME=str(runtime),LD_LIBRARY_PATH=str(runtime/"lib")),check=True)
        write_once(OUT/"env"/(name+"-wheels.json"),dict(parent=parent,parent_sha256=sha256(meta),pins=[],wheels={},deb=records))
        write_once(OUT/"env"/(name+".json"),versions)
        write_once(OUT/"runtime38.json",dict(interpreter=sha256(runtime/"bin/python3.8"),packages=records,
                                             release=sha256(DIR/"InRelease"),path=runtime.name))
        write_once(OUT/"profiles"/(name+".json"),{"python38":True,"scratch-root":True})
        print(name,len(versions))
if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    build()

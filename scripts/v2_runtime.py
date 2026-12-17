"""Assemble isolated runtime profiles from verified packages, without changing system Python."""
from v2_debs import *
import importlib.metadata as md
from v2_local import V1

def runtime():
    dest=CACHE/"swe-mile-runtime-39"
    packages=debian(PY)
    with lock("runtime39"):
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=CACHE,prefix="runtime-") as temp:
                extracted=Path(temp)/"packages"
                for pkg in packages.values():
                    subprocess.run(["dpkg-deb","-x",str(DEBS/Path(pkg["Filename"]).name),str(extracted)],check=True)
                base=Path(temp)/"new"
                (base/"bin").mkdir(parents=True)
                shutil.copyfile(extracted/"usr/bin/python3.9",base/"bin/python3.9")
                (base/"bin/python3.9").chmod(0o755)
                root=extracted/"usr/lib"
                shutil.copytree(root/"python3.9",base/"lib/python3.9",
                                ignore=lambda d,files:[n for n in files if (Path(d)/n).is_symlink()])
                for name in ("libffi.so.7","libssl.so.1.1","libcrypto.so.1.1","libmpdec.so.3"):
                    shutil.copyfile(root/"x86_64-linux-gnu"/name,base/"lib"/name)
                base.rename(dest)
        subprocess.run([str(dest/"bin/python3.9"),"-B","-S","-c",
            "import sys,ssl,ctypes,decimal,sqlite3;print(sys.version,ssl.OPENSSL_VERSION);assert sys.version_info[:3]==(3,9,2)"],
            env=dict(PYTHONHOME=str(dest),LD_LIBRARY_PATH=str(dest/"lib")),check=True)
        write_once(OUT/"runtime39.json",dict(interpreter=sha256(dest/"bin/python3.9"),packages=packages,
            release=RELEASE,index=INDEX,path=dest.name))

def build(code):
    net=code=="net"
    parent=BASE+"-v2-xknx2" if net else BASE+"-v2-json"
    name=BASE+"-v2-"+code
    src=CACHE/parent
    dest=CACHE/name
    path=OUT/"env"/(parent+".json")
    assert installed_packages(src/"deps")==read(path)
    if not net:runtime()
    record=dict(parent=parent,parent_sha256=sha256(path),wheels={},pins=[])
    with lock(name), tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        tmp=Path(tmp)
        env=tmp/"build"
        deps=env/"deps"
        shutil.copytree(src/"usr",env/"usr")
        if net:
            assert sha256(DEBS/NET)==NETHASH
            shutil.copytree(src/"deps",deps)
            subprocess.run(["dpkg-deb","-x",str(DEBS/NET),str(tmp/"deb")],check=True)
            for f in (tmp/"deb/usr/lib/python3/dist-packages").glob("netifaces*"):
                assert not (deps/f.name).exists()
                (shutil.copytree if f.is_dir() else shutil.copyfile)(f,deps/f.name)
            record["deb"]={NET:NETHASH}
            flags=dict(pytest=["-p","pytest_asyncio.plugin"])
        else:
            deps.mkdir(parents=True)
            # Keep pure-Python dependencies only. Never load a CPython 3.10 extension in 3.9.
            include=set(("pytest packaging pluggy iniconfig tomli typing-extensions exceptiongroup mock "
                "requests idna certifi urllib3 six python-dateutil attrs jsonschema pytz click jinja2 "
                "setuptools pyparsing filelock sortedcontainers appdirs freezegun pytoml toml "
                "defusedxml beautifulsoup4 soupsieve colorama platformdirs python-slugify").split())
            for dist in md.distributions(path=[str(src/"deps")]):
                key=dist.name.lower().replace("_","-")
                if key not in include: continue
                for f in dist.files:
                    if ".." in f.parts or f.is_absolute() or f.suffix in (".pyc",".so"):continue
                    path=src/"deps"/f
                    if not path.is_file():continue
                    target=deps/f
                    target.parent.mkdir(exist_ok=True,parents=True)
                    shutil.copyfile(path,target)
            assert set(installed_packages(deps))==include
            record["include"]=sorted(include)
            flags={"python39":True}
        versions=installed_packages(deps)
        if not dest.exists(): env.rename(dest)
        assert installed_packages(dest/"deps")==versions
        write_once(OUT/"env"/(name+"-wheels.json"),record)
        write_once(OUT/"profiles"/(name+".json"),flags)
        write_once(OUT/"env"/(name+".json"),versions)
        print("ready",name,len(versions))

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    assert sys.argv[1] in {"net","py39"}
    build(sys.argv[1])

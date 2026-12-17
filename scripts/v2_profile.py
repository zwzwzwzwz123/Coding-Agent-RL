"""V2 test environment selection. Retain the v1 namespace, resources and test contract."""
from contextlib import contextmanager
from pathlib import Path
import subprocess
import json
import ast
import re
import tempfile
import shutil
import os

from mile import agent, sandbox
from pool_profile import profile as v1_profile
from pool_local import ROOT

FLAGS=ROOT/"results/pool-v2/profiles"


def metadata(root):
    # Read entry points as literal strings only. Do not import or run setup.py.
    ver=re.search(r'(?m)^__version__\s*=\s*["\x27]([0-9a-z.\-]+)',(root/"pennylane/_version.py").read_text())[1]
    node=ast.parse((root/"setup.py").read_text())
    group="pennylane.plugins"
    blocks=[v for d in ast.walk(node) if isinstance(d,ast.Dict)
            for k,v in zip(d.keys,d.values) if isinstance(k,ast.Constant) and k.value==group]
    entries=ast.literal_eval(blocks[0])
    if not entries or not all(re.fullmatch(r"[\w.-]+\s*=\s*pennylane\.[\w.]+:\w+",s) for s in entries):
        raise ValueError("Unexpected entry point list")
    info=root/f"PennyLane-{ver}.dist-info"
    info.mkdir()
    (info/"METADATA").write_text(f"Metadata-Version: 2.1\nName: PennyLane\nVersion: {ver}\n")
    (info/"entry_points.txt").write_text(f"[{group}]\n"+"\n".join(entries)+"\n")


class TestProcess:
    """Inject only local environment controls into the exact bwrap command."""
    def __init__(self,flags):
        self.flags=flags

    def __getattr__(self,name):
        return getattr(subprocess,name)

    def run(self,cmd,*args,**kwargs):
        if cmd[0]!="prlimit":
            return subprocess.run(cmd,*args,**kwargs)
        cmd=list(cmd)
        start=cmd.index("--unshare-all")
        end=cmd.index("--",start)
        assert cmd[end+1:end+3]==["/usr/bin/python3","-S"]
        extra=[]
        variables=dict(OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1",OMP_NUM_THREADS="1",NUMEXPR_NUM_THREADS="1")
        flags=self.flags
        if flags.get("local-identity"):
            # Isolated NSS files only. Never expose the host's /etc or its users.
            if os.getuid()!=1000 or os.getgid()!=1000:
                raise RuntimeError("The training sandbox must use the recorded uid and gid 1000")
            for entry in ("passwd","group"):
                fixture=ROOT/"scripts"/"v2_sandbox"/entry
                extra.extend(["--ro-bind",str(fixture),"/etc/"+entry])
        if flags.get("python39") or flags.get("python38"):
            version="3.8" if flags.get("python38") else "3.9"
            runtime=Path.home()/(".local/share/swe-mile-runtime-"+version.replace(".",""))
            extra.extend(["--ro-bind",str(runtime),"/runtime"])
            cmd[end+1]="/runtime/bin/python"+version
            variables.update(PYTHONHOME="/runtime",LD_LIBRARY_PATH="/runtime/lib:/deps/_runtime_lib")
        if flags.get("scratch-root"):
            idx=cmd.index("/repo",start)
            assert cmd[idx-2]=="--ro-bind"
            root=Path(cmd[idx-1])
            mounts=["--tmpfs","/repo"]
            for f in sorted(root.iterdir()):
                if f.is_symlink() or not (f.is_file() or f.is_dir()):
                    raise ValueError("Unsupported top-level filesystem entry")
                mounts.extend(["--ro-bind",str(f),"/repo/"+f.name])
            cmd[idx-2:idx+1]=mounts
            end=cmd.index("--",start)
        if flags.get("mdao"):
            variables.update(OPENMDAO_WORKDIR="/tmp",OPENMDAO_REPORTS_DIR="/tmp/reports")
        if flags.get("pythonpath"):
            cmd[cmd.index("PYTHONPATH")+1]=flags["pythonpath"]+":/repo/src:/repo:/deps"
        for key,value in variables.items():
            extra.extend(["--setenv",key,value])
        for d in flags.get("temp",[]):
            if d not in {".hypothesis",".pytest_cache","reports","output","test-logs"}:
                raise ValueError(d)
            extra.extend(["--tmpfs","/repo/"+d])
        cmd[end:end]=extra
        return subprocess.run(cmd,*args,**kwargs)


@contextmanager
def profile(name,overlay=None):
    path=FLAGS/(name+".json")
    flags=json.loads(path.read_text()) if path.exists() else {}
    with v1_profile(name,overlay):
        orig=sandbox.subprocess
        original=sandbox.run_tests
        def with_flags(repo,args,timeout=40):
            args=[*flags.get("pytest",[]),*args]
            if not any(flags.get(k) for k in ("quant","prepare-temp","ply-cache")):
                return original(repo,args,timeout=timeout)
            with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as tmp:
                clone=Path(tmp)/"repo"
                shutil.copytree(repo,clone)
                if flags.get("quant"):
                    metadata(clone)
                if flags.get("prepare-temp"):
                    (clone/".hypothesis").mkdir(exist_ok=True)
                if flags.get("ply-cache"):
                    for filename in ("lextab.py","yacctab.py","parser.out","parsetab.py"):
                        # Only generated tables absent in the original source may be created.
                        path=clone/filename
                        if not path.exists():
                            path.symlink_to("/tmp/"+filename)
                return original(clone,args,timeout=timeout)
        try:
            sandbox.subprocess=TestProcess(flags)
            sandbox.run_tests=agent.run_tests=with_flags
            yield
        finally:
            sandbox.subprocess=orig

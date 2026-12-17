"""Bounded Windows archive prefetch followed by WSL CPU screen. No model/cloud operations."""
import sys,subprocess,json,os,re
from pathlib import Path
from v2_local import ROOT, OUT, PLANS, read, write_once, now

def command(key,action,parts,wsl=True,env="swe-mile-next"):
    log=ROOT/"logs"/f"v2-{key}-{action}.log"
    args=["python3" if wsl else sys.executable,"-B","-u",*parts]
    if wsl:
        args=["wsl.exe","-e","bash","-lc",
            'export MILE_CACHE="$HOME/.local/share/'+env+'" PYTHONDONTWRITEBYTECODE=1 '
            'OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1; '
            'export PYTHONPATH="$HOME/.local/share/swe-mile-next/tools-deps:$PWD/SWE-MILE:$PWD/scripts:$PWD"; '
            'exec "$@"',"v2",*args]
    with log.open("ab") as dest:
        result=subprocess.run(args,stdout=dest,stdin=subprocess.DEVNULL,cwd=ROOT)
    if result.returncode:
        print(now(),key,action,"failed",result.returncode,flush=True)
        return False
    return True

def batch(spec):
    name,env,tasks,workers,*limits=spec
    assert re.fullmatch("[a-z0-9-]+",name)
    if not env.startswith("swe-mile-next"):
        env="swe-mile-next-v2-"+env
    assert re.fullmatch("swe-mile-next[-a-z0-9]*",env)
    if env!="swe-mile-next" and not any((d/"env"/(env+".json")).is_file() for d in (OUT,ROOT/"results/pool-local")):
        print(name,"environment not available",env,flush=True)
        return
    print(now(),"start",name,len(tasks),env,flush=True)
    script="scripts/v2_local.py"
    if not command(name,"plan",[script,"plan",name,"--env",env,"--tasks",*tasks],env=env):
        return
    seconds,downloads=limits if limits else (55,4)
    if not command(name,"fetch",[script,"fetch",name,"--workers",str(downloads),"--seconds",str(seconds)],False):
        return
    if command(name,"screen",[script,"screen",name,"--env",env,"--workers",str(workers)],env=env):
        print(name,(ROOT/"logs"/f"v2-{name}-screen.log").read_text().splitlines()[-2:],flush=True)

if __name__=="__main__":
    label=sys.argv[1]
    assert re.fullmatch("[a-z0-9-]+",label)
    path=OUT/"queues"/(label+".json")
    if len(sys.argv)>2:
        write_once(path,json.loads(sys.argv[2]))
    for job in read(path):
        batch(job)

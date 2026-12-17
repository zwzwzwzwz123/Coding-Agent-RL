"""Check deterministic offline edit plans against the real per-turn and context limits.

All calls come from the trusted offline verifier. No policy invocation or reward sample.
Records include only hashes, lengths and test evidence. Never publish edits to the agent.
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from mile import sandbox
from mile.guided import GuidedAgent
from pool_controller import checked_grade
from pool_profile import profile as legacy
from v2_local import ROOT, read, lock, write_once, sha256
from v2_profile import profile
from v2_replay import REPLAYS, edit_sequence
from v2_selection import assemble

# Keep only the specified original hunks for the additional scope check. The
# original full reference, projected reference and all test files stay untouched.
SCOPED={
    "ipython__traitlets-274":{"traitlets/traitlets.py":[1455,1804]},
    "pybamm-team__pybamm-669":{"pybamm/parameters/parameter_values.py":[502]},
    "narwhals-dev__narwhals-1814":{
        "narwhals/_arrow/dataframe.py":None, "narwhals/_arrow/utils.py":None,
        "narwhals/_pandas_like/dataframe.py":None,"narwhals/_pandas_like/utils.py":None},
    "xknx__xknx-832":{
        "xknx/io/request_response/connect.py":None,"xknx/io/request_response/tunnelling.py":None,
        "xknx/io/tunnel.py":None,"xknx/io/udp_client.py":[213],"xknx/knxip/connect_response.py":None},
}
SECOND={
    "d0c-s4vage__pfp-121":{"pfp/fields.py":None,"pfp/interp.py":[398,428,1139,1176,1821,2057]},
}
THIRD={
    "d0c-s4vage__pfp-121":{"pfp/fields.py":None,
                          "pfp/interp.py":[398,428,1139,1176,1584,1666,1821,2057,2185]},
}

def two_edits(name,old,target,merge):
    # A large list addition can be typed in two valid increments.
    literal='    "AES-192-CBC",'
    assert literal in target and literal not in old
    left=target.index(literal)
    split=target.index("\n",left+(target.index("]",left)-left)//2)+1
    middle=target[:split]+target[target.index("]",left):]
    return edit_sequence(name,old,middle,merge)+edit_sequence(name,middle,target,merge)

def list_insertion(name,old,target,merge):
    # Only subdivide the inserted literal. Replacing an entire list could
    # introduce a circular match if a similar literal exists later in the file.
    result=[]
    for call in edit_sequence(name,old,target,merge):
        entry=json.loads(call)
        if "data_ciphers = [" in entry["new"] and len(call)>1800:
            text=entry["new"]
            first=text.index("data_ciphers = [")
            end=text.index("]",first)
            mid=text.index("\n",(first+end)//2)+1
            marker=text[:mid]+text[end:]
            anchor=text[text.rindex("\n",first,mid-1)+1:mid]+"]"
            assert marker.count(anchor)==1
            parts=[dict(entry,new=marker),dict(entry,old=anchor,new=anchor[:-1]+text[mid:end]+"]")]
            result.extend(json.dumps(x,ensure_ascii=False,separators=(",",":")) for x in parts)
        else:
            result.append(call)
    return result
def subset(patch,spec):
    parts=[]
    seen=set()
    for chunk in re.split(r"(?m)(?=^diff --git )",patch):
        if not chunk.startswith("diff --git "):continue
        path=chunk.split()[2][2:]
        if path not in spec:continue
        selected=spec[path]
        if selected is None:
            parts.append(chunk)
        else:
            header,*hunks=re.split(r"(?m)(?=^@@ -)",chunk)
            by_line={int(re.match(r"^@@ -(\d+)",h)[1]):h for h in hunks}
            assert len(by_line)==len(hunks)
            parts.append(header+"".join(by_line[i] for i in selected))
        seen.add(path)
    assert seen==set(spec) and parts
    return "".join(parts)

@contextmanager
def tokenizer():
    program=shutil.which("python.exe") or "python3"
    with subprocess.Popen([program,"-B","-X","utf8","scripts/v2_tokens.py"],cwd=ROOT,
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding="utf8") as proc:
        meta=json.loads(proc.stdout.readline())
        def measure(messages):
            proc.stdin.write(json.dumps(messages,ensure_ascii=True)+"\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())
        try:
            yield meta,measure
        finally:
            proc.stdin.close()
            assert proc.wait(timeout=15)==0

def fits(rec):
    return (0<rec["edits"]<=12 and len(rec["tokens"]["replies"])==rec["edits"]+3
            and len(rec["tokens"]["prompts"])==len(rec["tokens"]["replies"])
            and max(rec["tokens"]["replies"])+1<=768
            and max(rec["tokens"]["prompts"])+768<=10240)

def check(row,meta,measure,label,merge,scoped):
    task=row["task"]
    dest=REPLAYS/label/(task+".json")
    primary=REPLAYS/"primary"/dest.name
    prior=read(primary)
    raw=read(ROOT/row["inputs"][0]["path"])
    proof=read(ROOT/row["proof"])
    assert prior["status"]=="pass" and prior["proof"]==row["proof_sha256"]
    plan={"compact2":SECOND,"compact3":THIRD}.get(label,SCOPED).get(task) if scoped else None
    with lock("replay-"+task):
        if dest.exists():
            rec=read(dest)
            assert rec["primary"]==sha256(primary) and rec["tokenizer"]==meta
            assert rec["scope"]==plan and rec["merge"]==merge
            return rec["status"]
        start=time.monotonic()
        rec=dict(task=task,primary=sha256(primary),tokenizer=meta,status="error",merge=merge,scope=plan)
        adapter=legacy if row.get("v1_decision") else profile
        try:
            with adapter(row["environment"]),tempfile.TemporaryDirectory(dir=sandbox.CACHE) as d:
                a=GuidedAgent(raw,turns=15,train=False)
                try:
                    assert a.state==prior["state"]
                    destdir=Path(d)/"reference"
                    shutil.copytree(a.repo,destdir)
                    sandbox.apply_patch(destdir,subset(raw["patch"],plan) if plan else raw["patch"])
                    calls=[]
                    for name in proof["editable"]:
                        target=(destdir/name).read_bytes().decode()
                        method=edit_sequence
                        if task=="openwisp__netjsonconfig-325" and name.endswith("/schema.py"):
                            if label=="compact2":method=two_edits
                            elif label.startswith("compact") and label!="compact1":method=list_insertion
                        calls.extend(method(name,a.files[name],target,merge))
                    first=json.loads(calls[0])
                    pos=a.files[first["path"]].index(first["old"])
                    line=1+a.files[first["path"]][:pos].count("\n")
                    a.consume(dict(text=json.dumps(dict(tool="search",query=Path(first["path"]).name))))
                    a.consume(dict(text=json.dumps(dict(tool="read_file",path=first["path"],
                                                        start=max(1,line-3),end=line+6))))
                    assert a.steps[-1]["ok"] and a.steps[0]["valid"]
                    rec["edits"]=len(calls)
                    rec["action_hashes"]=[hashlib.sha256(c.encode()).hexdigest() for c in calls]
                    if not plan and merge==1450 and label=="limits":
                        assert rec["action_hashes"]==[x["sha256"] for x in prior["actions"]]
                    if len(calls)>12:
                        rec["status"]="turn-limit"
                    else:
                        for call in calls:
                            assert not a.stop
                            a.consume(dict(text=call))
                            step=a.steps[-1]
                            assert step["ok"] and step["valid"] and len(step["changed"])==1
                        for name in proof["editable"]:
                            assert (destdir/name).read_bytes()==(a.repo/name).read_bytes()
                        assert not a.stop
                        a.consume(dict(text='{"tool":"submit"}'))
                        assert len(a.steps)<=15 and a.stop in ("turns","submit")
                        rec["tokens"]=measure(a.messages)
                        if not fits(rec):
                            rec["status"]="token-limit"
                        else:
                            if plan:
                                grade=checked_grade(raw,a.repo)
                                rec["edited"]=grade
                                assert grade["solved"] and grade["results"]==prior["edited"]["results"],"scoped reference mismatch"
                            rec["status"]="pass"
                finally:
                    a.close()
        except Exception as exc:
            rec["error"]=type(exc).__name__+": "+str(exc)[:250]
        rec["seconds"]=round(time.monotonic()-start,3)
        write_once(dest,rec)
        print(task,rec["status"],rec.get("edits"),max(rec.get("tokens",{}).get("replies",[0])),
              rec.get("error",""),flush=True)
        return rec["status"]

def run(job):
    rows,label,merge,scoped=job
    with tokenizer() as (meta,measure):
        return Counter(check(r,meta,measure,label,merge,scoped) for r in rows)

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Use assertions")
    ap=argparse.ArgumentParser()
    ap.add_argument("--label",default="limits")
    ap.add_argument("--scoped",action="store_true")
    ap.add_argument("--merge",type=int,default=1450)
    ap.add_argument("--tasks",nargs="+")
    ap.add_argument("--workers",type=int,choices=(1,2,3),default=2)
    ap.add_argument("--limit",type=int)
    args=ap.parse_args()
    assert re.fullmatch("limits|compact[0-9]+",args.label)
    if args.label=="limits":assert not args.scoped and args.merge==1450
    with lock("v2-limits"):
        _,rows,_=assemble()
        if args.tasks:
            rows=[r for r in rows if r["task"] in args.tasks]
            assert set(args.tasks)=={r["task"] for r in rows}
        rows=rows[:args.limit]
        with ProcessPoolExecutor(args.workers) as pool:
            jobs=[(rows[i::args.workers],args.label,args.merge,args.scoped) for i in range(args.workers)]
            print(sum(pool.map(run,jobs),Counter()))

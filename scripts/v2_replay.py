"""Offline environment canary: real edit_file JSON, no generation and no policy calls."""
import argparse,hashlib,json,difflib,shutil,tempfile,time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
from v2_local import ROOT,STORE,OUT,V1,lock,read,sha256,write_once,activate
from mile import sandbox
from mile.guided import GuidedAgent
from pool_profile import profile as legacy
from v2_profile import profile
from v2_selection import assemble
from pool_controller import checked_grade

REPLAYS=STORE/"replay"

def edit_sequence(name,old,new,merge=1450):
    """Plan exact unique replacements in reverse order. No edits to tests or generated files."""
    x=old.splitlines(True)
    y=new.splitlines(True)
    changes=[(i,j,a,b) for tag,i,j,a,b in difflib.SequenceMatcher(None,x,y,autojunk=False).get_opcodes() if tag!="equal"]
    # Keep related changes together. Spaced-out changes can have very different locations.
    groups=[]
    for hunk in changes:
        i,j,a,b=hunk
        if groups and len("".join(x[groups[-1][0]:j]))+len("".join(y[groups[-1][2]:b]))<merge:
            groups[-1]=(groups[-1][0],j,groups[-1][2],b)
        else:groups.append(hunk)
    content=old
    actions=[]
    for i,j,a,b in reversed(groups):
        lo=len("".join(x[:i]))
        hi=lo+len("".join(x[i:j]))
        assert content[lo:hi]=="".join(x[i:j])
        for span in (0,12,32,64,128,300,600,1200,3000):
            start=max(0,lo-span)
            end=min(len(content),hi+span)
            match=content[start:end]
            if match and content.count(match)==1:
                target=content[start:lo]+"".join(y[a:b])+content[hi:end]
                if len(target)>6000:raise ValueError("edit exceeds new field limit")
                action=json.dumps(dict(tool="edit_file",path=name,old=match,new=target),ensure_ascii=False,separators=(",",":"))
                actions.append(action)
                content=content[:start]+target+content[end:]
                break
        else:raise ValueError("no unique exact match")
    assert content==new
    return actions

def replay(row,label):
    activate()
    task=row["task"]
    path=REPLAYS/label/(task+".json")
    with lock("replay-"+task):
        if path.exists():
            prior=read(path)
            assert prior["proof"]==row["proof_sha256"]
            return prior["status"]
        raw=read(ROOT/row["inputs"][0]["path"])
        proof=read(ROOT/row["proof"])
        expected=read(ROOT/row["inputs"][2]["path"])["checks"]
        start=time.monotonic()
        data=dict(task=task,proof=row["proof_sha256"],env=row["environment"],actions=[],status="error")
        adapter=legacy if row.get("v1_decision") else profile
        try:
            with adapter(row["environment"]), tempfile.TemporaryDirectory(dir=sandbox.CACHE) as temp:
                agent=GuidedAgent(raw,turns=15,train=False)
                try:
                    assert len(agent.messages)==2 and raw["problem_statement"][:4800] in agent.messages[1]["content"]
                    data["state"]=agent.state
                    data["public_files"]=len(agent.source_paths)
                    data["public_tests"]=len(agent.public_tests)
                    assert set(proof["editable"])<=set(agent.source_paths)
                    base=checked_grade(raw,agent.repo)
                    data["base"]=base
                    assert base["rc"]==1 and base["results"]==expected[0]["results"],"base mismatch"
                    gold=Path(temp)/"reference"
                    shutil.copytree(agent.repo,gold)
                    sandbox.apply_patch(gold,raw["patch"])
                    for filename in proof["editable"]:
                        target=(gold/filename).read_bytes().decode()
                        for call in edit_sequence(filename,agent.files[filename],target):
                            reply=agent.act(call)
                            assert reply["valid"] and reply["ok"] and reply["changed"]==[filename],reply["observation"][:80]
                            data["actions"].append(dict(path=filename,chars=len(call),sha256=hashlib.sha256(call.encode()).hexdigest()))
                        assert (agent.repo/filename).read_bytes().decode()==target
                    assert data["actions"] and agent.state!=data["state"]
                    probe=checked_grade(raw,agent.repo)
                    data["edited"]=probe
                    assert probe["rc"]==0 and probe["solved"] and probe["results"]==expected[1]["results"],"reference mismatch"
                    data["status"]="pass"
                finally:
                    agent.close()
        except Exception as exc:
            data["error"]=type(exc).__name__+": "+str(exc)[:340]
        data["elapsed"]=round(time.monotonic()-start,3)
        write_once(path,data)
        print(task,data["status"],len(data["actions"]),data["elapsed"],data.get("error",""),flush=True)
        return data["status"]

def run(arg):
    return replay(*arg)

if __name__=="__main__":
    if not __debug__:raise RuntimeError("Assertions required")
    ap=argparse.ArgumentParser()
    ap.add_argument("--workers",type=int,choices=[1,2,3],default=2)
    ap.add_argument("--label",choices=["primary","retry"],default="primary")
    ap.add_argument("--limit",type=int)
    ap.add_argument("--tasks",nargs="+")
    args=ap.parse_args()
    with lock("replay-batch"):
        rows,selected,_=assemble()
        jobs=[r for r in selected if not args.tasks or r["task"] in args.tasks]
        if args.tasks:assert {r["task"] for r in jobs}==set(args.tasks)
        jobs=jobs[:args.limit]
        with ProcessPoolExecutor(args.workers) as pool:
            print(Counter(pool.map(run,[(r,args.label) for r in jobs])))

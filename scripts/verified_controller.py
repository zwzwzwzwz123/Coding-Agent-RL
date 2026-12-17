"""Guarded, training-only entry for v2.1 data with a separate verified rollout protocol.

Default action verifies immutable inputs and both routes without creating a worker.
The original pool_controller, v2_controller, agent, credit, run and worker stay frozen.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import math
import os
from pathlib import Path
import subprocess
import sys

from mile import agent, guided, run, sandbox, target_identity, upstream, validity, verified_rollout
from optimization import inspect_update
from pool_local import ROOT, read, sha256, write_once
from v2_controller import verify, enter
from v2_freeze import FINAL, OVERLAY
from v2_local import lock
from verified_release import RELEASE, config_path, load_release

PROTOCOL=ROOT/"results/pretrain-audit/v1/protocol.json"
ARMS=("full","zero")


def run_name(arm):
    if arm not in ARMS:
        raise ValueError("unknown arm")
    return f"pool-v2-1-{validity.VERSION}-{arm}"


def current_protocol():
    sources=[Path(__file__).resolve(), ROOT/"mile/validity.py", ROOT/"mile/verified_rollout.py",
             ROOT/"mile/target_identity.py", ROOT/"scripts/optimization.py",
             ROOT/"SWE-MILE/rllm/rewards/milestone_reward.py",
             ROOT/"SWE-MILE/rllm/harnesses/action_event.py",ROOT/"SWE-MILE/rllm/trainer/dynamic_sampling.py",
             ROOT/"SWE-MILE/rllm/trainer/algorithms/rl_algo.py",ROOT/"SWE-MILE/rllm/data/swerebench_v2_builder.py"]
    return dict(version=validity.VERSION, attempts=validity.ATTEMPTS, min_valid=validity.MIN_VALID,
                controlled_partial="confirmed_edit_syntax_only", outcome="frozen", loss="accepted_response_tokens",
                upstream=upstream.REVISION, v2=sha256(FINAL/"lock.json"),
                files={p.relative_to(ROOT).as_posix():sha256(p) for p in sources},
                release=sha256(RELEASE/"lock.json"), target_identity="unique_f2p_complete_p2p_members",
                configs={arm:sha256(config_path(arm)) for arm in ARMS})


def protocol_hash():
    if current_protocol()!=read(PROTOCOL):
        raise RuntimeError("protocol drift: never reuse a run or change just one arm")
    # Windows checkout on /mnt/c. Normalize line endings only for git's status
    # check. Files actually imported above are also pinned byte-for-byte.
    git=["git","-c","safe.directory="+str(ROOT/"SWE-MILE"),"-c","core.autocrlf=true",
         "-c","core.filemode=false","-C",str(ROOT/"SWE-MILE")]
    if (subprocess.check_output(git+["rev-parse","HEAD"],text=True).strip()!=upstream.REVISION or
            subprocess.check_output(git+["status","--porcelain","--","rllm"],text=True).strip()):
        raise RuntimeError("upstream checkout changed")
    return sha256(PROTOCOL)


def config_for(arm,manifest):
    if arm not in ARMS:
        raise ValueError("unknown arm")
    cfg=read(config_path(arm))
    split=read(ROOT/cfg["split"])
    if (split["eval"] or list(manifest)!=split["train"] or cfg["lam"]!=(.2 if arm=="full" else 0)
            or cfg["k"]!=validity.ATTEMPTS or not cfg["dynamic"] or cfg["passes"]!=1
            or run.training_rounds(cfg,split,OVERLAY)!=[list(enumerate(manifest))]):
        raise ValueError("wrong paired training schedule")
    return cfg


def check_routes(manifest):
    """Enter every real profile but stop before any generation or file creation."""
    full,zero=[config_for(a,manifest) for a in ARMS]
    assert dict(full,lam=0)==zero
    before=(agent.ROOT,agent.CACHE,sandbox.CACHE,sandbox.run_tests,agent.run_tests,agent.grade,guided.GuidedAgent)
    routes=[]
    for cfg in (full,zero):
        arm=[]
        for i,(task,row) in enumerate(manifest.items()):
            assert row["index"]==i and row["role"]=="common-train" and row["group_seed"]==cfg["seed"]+100*i
            with enter(row):
                assert agent.ROOT==OVERLAY and agent.CACHE==sandbox.CACHE and sandbox.CACHE.name==row["environment"]
                assert sandbox.run_tests is agent.run_tests
                raw=agent.load_task(task)
                assert raw["base_commit"]==row["base_commit"]
                base=read(agent.ROOT/"data/scale/recheck"/(task+".json"))["checks"][0]
                validity.require_base(raw,base,base)
                with target_identity.hidden_only(raw,row["verified_aliases"]), verified_rollout.guided_training(raw,base,{}):
                    assert issubclass(guided.GuidedAgent,verified_rollout.VerifiedAgent)
                    assert sandbox.run_tests is not agent.run_tests
                arm.append((task,i,row["group_seed"],row["adapter"],row["environment"],
                            row["fingerprint"]["sha256"],cfg["k"]))
            assert before==(agent.ROOT,agent.CACHE,sandbox.CACHE,sandbox.run_tests,agent.run_tests,agent.grade,guided.GuidedAgent)
        routes.append(arm)
    assert routes[0]==routes[1]
    print("v2.1 paired routes",len(routes[0])*2,"groups; 0 policy calls; 0 evaluations",flush=True)


def validate_audit(obj,audit,cfg,step):
    """Reject an incoherent worker receipt before consuming another group."""
    if (audit["policy_before"]!=obj["policy"] or audit["policy"]==obj["policy"] or
            audit["trained_tokens"]!=obj["validity"]["update_tokens"] or
            audit["masked_prompt_tokens"]!=sum(len(s["prompt_ids"]) for r in obj["trajectories"] for s in r["steps"]) or
            audit["step"]!=step or not 0 <= audit["max_reload_logp_error"] <= .002 or
            not math.isfinite(audit["weight_delta_l2"]) or audit["weight_delta_l2"]<=0):
        raise RuntimeError("inconsistent update audit")
    inspect_update(obj,audit,cfg)


def check_history(root, manifest, cfg, protocol):
    """A failed common environment cannot silently create a hole in the paired order."""
    path=root/"train.json"
    history=read(path) if path.exists() else []
    if len(history)>len(manifest):
        raise RuntimeError("run is longer than the paired schedule")
    policy=None
    step=0
    for i,event in enumerate(history):
        task=list(manifest)[i]
        row=manifest[task]
        name=f"train-00-{i:03d}-{task}"
        if (event.get("name")!=name or event.get("task")!=task or event.get("epoch")!=0
                or event.get("seed")!=row["group_seed"] or event.get("protocol")!=protocol
                or event.get("lam")!=cfg["lam"] or (policy and event["policy"]!=policy)):
            raise RuntimeError("resumption would change the paired schedule or policy chain")
        record=verified_rollout.read_record(root/(name+".json.gz"),{k:event[k] for k in
                  ("policy","task","seed","protocol","lam","resolution","validity","summary",
                   "mode","adapter","environment","fingerprint")})
        if (record["mode"]!="train" or record["adapter"]!=row["adapter"] or
                record["environment"]!=row["environment"] or record["fingerprint"]!=row["fingerprint"]["sha256"]):
            raise RuntimeError("wrong training environment in history")
        verified_rollout.validate_steps(record["trajectories"]+record["quarantine"],cfg,record["policy"],record["seed"])
        if (record["resolution"]=="mixed")!=("checkpoint" in event):
            raise RuntimeError("missing or unexpected update")
        policy=event["policy"]
        if "checkpoint" in event:
            step+=1
            audit=event["audit"]
            if event["checkpoint"]!=f"runs/{root.name}/step-{step:03d}":
                raise RuntimeError("unexpected checkpoint chain")
            validate_audit(record,audit,cfg,step)
            policy=audit["policy"]
        elif "audit" in event:
            raise RuntimeError("unpaired audit")
    return len(history)


@contextmanager
def instrument(manifest,cfg,digest,arm):
    """Install one recorder under the same exclusive controller lock as v2."""
    prior,argv,client=run.record_group,sys.argv,run.Client
    record=verified_rollout.make_recorder(manifest,cfg,digest,enter)
    pending=None
    def guarded(remote,task_id,k,train,config,seed,root,name,policy):
        nonlocal pending
        try:
            pending=record(remote,task_id,k,train,config,seed,root,name,policy)
            return pending
        except Exception as exc:
            run.append(root,dict(event="group_stopped",task=task_id,seed=seed,group=name,policy=policy,
                                 protocol=digest,kind=type(exc).__name__,cause=type(exc.__cause__).__name__))
            if isinstance(exc,(sandbox.EnvironmentError,subprocess.TimeoutExpired)):
                raise RuntimeError("group-wide environment failure; repair before resuming") from exc
            raise

    class GuardedClient(client):
        def __call__(self,op,**kwargs):
            nonlocal pending
            if op=="update":
                if pending is None or pending["resolution"]!="mixed":
                    raise RuntimeError("update without a mixed verified group")
                expected=[{k:s[k] for k in ("prompt_ids","output_ids","advantage","policy")}
                          for r in pending["trajectories"] for s in r["steps"]]
                if kwargs["items"]!=expected or kwargs["epochs"]!=cfg["epochs"] or kwargs["kl"]!=cfg["kl"]:
                    raise RuntimeError("unverified update payload")
            result=super().__call__(op,**kwargs)
            if op=="reset":
                self.completed=result["step"]
                if not kwargs.get("checkpoint") and (self.completed or self.ready["policy"]!=result["policy"]):
                    raise RuntimeError("expected fresh initial policy")
                common=ROOT/"runs"/f"pool-v2-1-{validity.VERSION}-initial.json"
                write_once(common,dict(protocol=digest,policy=self.ready["policy"],trainable=self.ready["trainable"],
                                       torch=self.ready["torch"]))
            elif op=="update":
                self.completed+=1
                validate_audit(pending,result,cfg,self.completed)
                pending=None
            return result
    try:
        run.record_group,run.Client=guarded,GuardedClient
        sys.argv=["mile.run","--run",run_name(arm),"--config",str(config_path(arm)),"--mode","train"]
        yield
    finally:
        run.record_group,sys.argv,run.Client=prior,argv,client


def launch(arm,manifest):
    if arm not in ARMS or not os.environ.get("MILE_WORKER") or not os.environ.get("MILE_STOP_AT"):
        raise RuntimeError("explicit arm, authorized worker and new deadline required")
    run.budget()
    digest=protocol_hash()
    cfg=config_for(arm,manifest)
    root=ROOT/"runs"/run_name(arm)
    if root.exists() and not (root/"protocol.json").exists() and any(root.iterdir()):
        raise RuntimeError("unversioned output directory")
    if (root/"protocol.json").exists() and sha256(root/"protocol.json")!=digest:
        raise RuntimeError("run uses a different protocol")
    count=check_history(root,manifest,cfg,digest)
    if count==len(manifest):
        print("training already complete",arm,count)
        return
    write_once(root/"protocol.json",read(PROTOCOL))
    if sha256(root/"protocol.json")!=digest:
        raise RuntimeError("protocol serialization changed")
    with instrument(manifest,cfg,digest,arm):
        run.run_main()
    if check_history(root,manifest,cfg,digest)!=len(manifest):
        raise RuntimeError("incomplete paired run")


def main():
    if not __debug__:
        raise RuntimeError("use Python assertions")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=["verify","train"],nargs="?",default="verify")
    p.add_argument("--arm",choices=ARMS)
    p.add_argument("--deep",action="store_true")
    p.add_argument("--smoke",action="store_true")
    args=p.parse_args()
    if (args.action=="train")!=bool(args.arm):
        p.error("only train takes an explicit arm")
    with lock("pool-v2"):
        print("protocol",protocol_hash(),flush=True)
        verify(args.deep or args.action=="train",args.smoke)
        manifest=load_release()
        check_routes(manifest)
        if args.action=="train":
            launch(args.arm,manifest)


if __name__=="__main__":
    main()

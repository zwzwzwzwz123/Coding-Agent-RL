"""Resumable local controller. One remote process serves generation and PPO in alternation."""
from __future__ import annotations
import argparse
import datetime as dt
import fcntl
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
from collections import Counter

from .agent import roll_group
from .credit import assign_group
from .sandbox import ROOT, EnvironmentError
from .prepare import save

TZ = dt.timezone(dt.timedelta(hours=8))


def now():
    return dt.datetime.now(TZ).isoformat(timespec="seconds")


def log(*args):
    print(now(), *args, flush=True)


def budget():
    if os.getenv("MILE_STOP_AT"):
        deadline = dt.datetime.fromisoformat(os.environ["MILE_STOP_AT"])
        if (deadline - dt.datetime.now(TZ)).total_seconds() < 180:
            raise TimeoutError("Insufficient authorized GPU time, stopping before next request.")


class Client:
    def __init__(self, output):
        cmd = shlex.split(os.environ.get("MILE_WORKER", f"{sys.executable} -u -m mile.worker"))
        self.err = (output / "worker.log").open("a")
        self.child = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
                                      cwd=ROOT, bufsize=1024*1024)
        self.ready = self.receive()
        log("ready", self.ready)

    def receive(self):
        line = self.child.stdout.readline()
        if not line:
            raise RuntimeError(f"Worker exit {self.child.poll()}. Inspect {self.err.name}")
        msg = json.loads(line)
        if "error" in msg:
            raise RuntimeError(msg["error"])
        return msg["ok"]

    def __call__(self, op, **kwargs):
        budget()
        self.child.stdin.write((json.dumps({"op":op, **kwargs}, separators=(",", ":"))+"\n").encode())
        self.child.stdin.flush()
        return self.receive()

    def close(self):
        if self.child.poll() is None:
            try:
                self.child.stdin.write(b'{"op":"exit"}\n')
                self.child.stdin.close()
                self.child.wait(20)
            except (OSError, subprocess.TimeoutExpired):
                self.child.terminate()
        self.err.close()


def metrics(group):
    steps = [s for r in group for s in r["steps"]]
    tools = Counter(s["tool"] or "invalid" for s in steps)
    return {"solved": sum(r["solved"] for r in group), "n":len(group),
            "reward":[r["reward"] for r in group], "turns":len(steps),
            "edits":sum(bool(s["changed"]) for s in steps), "tools":dict(tools),
            "invalid":sum(not s["valid"] for s in steps),
            "tool_errors":sum(not s["ok"] for s in steps),
            "action_truncations":sum(s["truncated"] for s in steps),
            "stops":dict(Counter(r["stop"] for r in group)),
            "max_prompt":max(len(s["prompt_ids"]) for s in steps),
            "generated":sum(len(s["output_ids"]) for s in steps),
            "final_fixed":[r["final"]["fixed"] for r in group],
            "regressions":[r["final"]["p2p"]-r["final"]["stable"] for r in group]}


def progress(turn, agents, batch):
    kinds = ["limit" if g.get("limit") else (a.steps[-1]["tool"] or "invalid") +
             ("" if a.steps[-1]["ok"] else "!") for a,g in zip(agents,batch)]
    log(f"t{turn+1}", " ".join(kinds), "output", [len(g.get("output_ids", [])) for g in batch])


def record_group(remote, task_id, k, train, cfg, seed, root, name, policy):
    path = root / (name + ".json.gz")
    if path.exists():
        with gzip.open(path, "rt") as f:
            obj = json.load(f)
        if obj["policy"] != policy or obj["task"] != task_id or obj["seed"] != seed:
            raise ValueError("incompatible group checkpoint")
        log("reuse", name)
        return obj
    start = time.monotonic()
    log("begin", name, task_id, "seed", seed, "policy", policy[:12])
    group = roll_group(remote, task_id, k, train, cfg, seed, progress)
    if not all(s["policy"] == policy for r in group for s in r["steps"]):
        raise RuntimeError("rollout used an unexpected policy")
    resolution = assign_group(group) if train else "eval"
    obj = dict(task=task_id, policy=policy, seed=seed, mode="train" if train else "eval",
               resolution=resolution, summary=metrics(group), trajectories=group, finished_at=now(),
               seconds=round(time.monotonic()-start, 3))
    temp = path.with_suffix(".writing")
    with gzip.open(temp, "wt", compresslevel=3) as f:
        json.dump(obj, f, separators=(",", ":"))
    temp.replace(path)
    log("finish", name, resolution, obj["summary"], obj["seconds"])
    return obj


def append(root, event):
    event = dict(time=now(), **event)
    with (root / "events.jsonl").open("a") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def training_rounds(cfg, split, root, first_pass=False):
    """Use a common retry list for scale arms. Seeds retain the original split indices."""
    tasks = split["train"][:cfg.get("max_train_tasks")]
    if len(set(tasks)) != len(tasks):
        raise ValueError("duplicate train task")
    regular = list(enumerate(tasks))
    if first_pass:
        return [regular]
    if not cfg.get("paired_retries"):
        return [regular] * cfg["passes"]
    if cfg["passes"] != 2:
        raise ValueError("paired retries require two rounds")
    plan = json.loads((ROOT / cfg["paired_retries"]).read_text())
    retry = plan["tasks"]
    if len(set(retry)) != len(retry) or not set(retry) <= set(tasks):
        raise ValueError("invalid retry schedule")
    if plan["train"] != tasks or plan["seed"] != cfg["seed"]:
        raise ValueError("schedule is for another experiment")
    snapshot = root/"retry-plan.manifest"
    if snapshot.exists():
        if json.loads(snapshot.read_text()) != plan:
            raise ValueError("retry schedule changed after launch")
    else:
        save(snapshot, plan)
    return [regular, [(tasks.index(task), task) for task in retry]]


def train(remote, cfg, split, root, run, first_pass=False):
    path = root / "train.json"
    history = json.loads(path.read_text()) if path.exists() else []
    accepted = [r for r in history if "checkpoint" in r]
    checkpoint = accepted[-1]["checkpoint"] if accepted else None
    state = remote("reset", checkpoint=checkpoint, lr=cfg["lr"], resume=bool(checkpoint))
    if checkpoint and state["policy"] != accepted[-1]["audit"]["policy"]:
        raise RuntimeError("checkpoint mismatch")
    rounds = training_rounds(cfg, split, root, first_pass)
    for epoch, order in enumerate(rounds):
        for i, task in order:
            if len(accepted) >= cfg["max_updates"]:
                break
            if any(r["task"] == task and r["epoch"] == epoch for r in history):
                continue
            if epoch and not cfg.get("paired_retries") and any(
                    r["task"] == task and r["resolution"] in ("easy", "passed_uniform") for r in history):
                continue
            seed = cfg["seed"] + 10000 * epoch + 100 * i
            name = f"train-{epoch:02d}-{i:03d}-{task}"
            try:
                obj = record_group(remote, task, cfg["k"], True, cfg, seed, root, name, state["policy"])
            except (EnvironmentError, subprocess.TimeoutExpired) as exc:
                log("training environment error", task, str(exc)[:300])
                append(root, {"event":"environment_error", "task":task, "epoch":epoch, "name":name,
                              "reason":str(exc)[:400], "policy":state["policy"]})
                continue
            event = {"epoch":epoch, "name":name, **{k:v for k,v in obj.items() if k != "trajectories"}}
            use = obj["resolution"] == "mixed" or not cfg["dynamic"]
            if use:
                items = [{k:s[k] for k in ("prompt_ids", "output_ids", "advantage", "policy")}
                         for r in obj["trajectories"] for s in r["steps"]]
                relpath = f"runs/{run}/step-{len(accepted)+1:03d}"
                log("update", relpath, "turns", len(items))
                stats = remote("update", items=items, checkpoint=relpath, epochs=cfg["epochs"], kl=cfg["kl"])
                if stats["policy_before"] != state["policy"] or stats["policy"] == state["policy"]:
                    raise RuntimeError("update audit mismatch")
                log("updated", stats)
                state = stats
                event.update(checkpoint=relpath, audit=stats)
                accepted.append(event)
            history.append(event)
            save(path, history)
            append(root, event)
        if len(accepted) >= cfg["max_updates"]:
            break
    log("train complete", len(history), "groups", len(accepted), "updates")
    return accepted[-1]["checkpoint"] if accepted else None


def evaluate(remote, cfg, split, root, label, checkpoint):
    state = remote("reset", checkpoint=checkpoint)
    log("eval", label, state)
    results = []
    for i, task in enumerate(split["eval"]):
        name = f"{label}-{i:03d}-{task}"
        seed = cfg.get("eval_seed", 908321) + 100*i
        try:
            obj = record_group(remote, task, cfg["eval_k"], False, cfg, seed, root, name, state["policy"])
            entry = {"name":name, **{k:v for k,v in obj.items() if k != "trajectories"},
                     "passed":[int(r["solved"]) for r in obj["trajectories"]]}
        except (EnvironmentError, subprocess.TimeoutExpired) as e:
            entry = {"name":name, "task":task, "environment_error":str(e)[:300]}
        results.append(entry)
        save(root / f"{label}.json", results)
    log(label, "complete", sum(sum(r.get("passed", [])) for r in results),
        "/", sum(len(r.get("passed", [])) for r in results))


def run_main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--config", type=Path, required=True)
    p.add_argument("--mode", choices=["train", "base", "post", "both", "all"], default="train")
    p.add_argument("--checkpoint")
    p.add_argument("--label")
    p.add_argument("--first-pass", action="store_true",
                   help="Complete the first paired training round, leaving the shared retry order open.")
    args = p.parse_args()
    if not re.fullmatch(r"[a-z0-9_-]+",args.run) or (args.label and not re.fullmatch(r"[a-z0-9_-]+",args.label)):
        p.error("Use lowercase run names")
    cfg = json.loads(args.config.read_text())
    if args.first_pass and (args.mode != "train" or not cfg.get("paired_retries")):
        p.error("--first-pass requires a paired training run")
    split = json.loads((ROOT / cfg["split"]).read_text())
    if set(split["train"]) & set(split["eval"]):
        raise ValueError("data overlap")
    root = ROOT / "runs" / args.run
    root.mkdir(parents=True, exist_ok=True)
    lock = (root / ".lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    for name, data in [("config",cfg), ("split",split)]:
        dst = root / f"{name}.json"
        if dst.exists() and json.loads(dst.read_text()) != data:
            raise RuntimeError("This run's configuration or split changed")
        save(dst, data)
    files = sorted((ROOT/"mile").glob("*.py"))
    sources = {str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    budget()
    launch = {"mode":args.mode}
    if args.first_pass:
        launch["first_pass"] = True
    if args.checkpoint:
        launch["checkpoint"] = args.checkpoint
    if args.label:
        launch["label"] = args.label
    append(root, {"event":"start", **launch, "sources":sources})
    remote = Client(root)
    try:
        checkpoint = args.checkpoint
        if args.mode in ("all", "train"):
            checkpoint = train(remote, cfg, split, root, args.run, args.first_pass)
        if args.mode in ("all", "base", "both"):
            evaluate(remote, cfg, split, root, "base", None)
        if args.mode in ("all", "post", "both"):
            if not checkpoint:
                accepted = [r for r in json.loads((root / "train.json").read_text()) if "checkpoint" in r]
                if not accepted:
                    raise ValueError("no trained checkpoint")
                checkpoint = accepted[-1]["checkpoint"]
            evaluate(remote, cfg, split, root, args.label or "post", checkpoint)
        append(root, {"event":"completed", **launch, "status":remote("status")})
    finally:
        remote.close()
        lock.close()


if __name__ == "__main__":
    run_main()

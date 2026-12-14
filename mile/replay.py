"""Re-execute recorded source edits in clean snapshots. No policy, no gold patch."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
import argparse
import gzip
import json
from pathlib import Path
import time
from .agent import Agent, load_task
from .sandbox import ROOT, grade
from .prepare import save


def replay_one(t):
    line_edits = any(s.get("edit_mode") == "lines" for s in t["steps"])
    if line_edits:
        from .focused import FocusedAgent
        actor = FocusedAgent(load_task(t["task"]), train=False)
    else:
        actor = Agent(load_task(t["task"]), train=False)
    observations = []
    try:
        for i, s in enumerate(t["steps"], 1):
            assert s["before"] == actor.state
            if line_edits and s["tool"] == "read_file" and s["ok"]:
                read = actor.act(s["text"])
                assert read["ok"] and read["observation"] == s["observation"]
            if s["changed"]:
                applied = actor.act(s["text"])
                assert applied["ok"] and applied["changed"] == s["changed"]
                if "probe" in s:
                    p = grade(actor.task, actor.repo)
                    observations.append(dict(turn=i, fixed=p["fixed"], stable=p["stable"], missing=len(p["missing"]),
                                             matched=p["results"] == s["probe"]["results"]))
            assert s["after"] == actor.state
        final = grade(actor.task, actor.repo)
        return dict(state=actor.state, probes=observations, solved=final["solved"],
                    matched=final["results"] == t["final"]["results"] and t["solved"] == final["solved"],
                    fixed=final["fixed"], stable=final["stable"], missing=len(final["missing"]))
    finally:
        actor.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True)
    parser.add_argument("--phase", default="train")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    start = time.monotonic()
    output = ROOT / "results" / args.run
    output.mkdir(exist_ok=True, parents=True)
    path = output / (args.phase + "-replay.json")
    results = {} if args.force or not path.exists() else json.loads(path.read_text())
    groups = sorted((ROOT/"runs"/args.run).glob(args.phase + "-*.json.gz"))
    if not groups:
        raise RuntimeError("no recorded groups")
    with ThreadPoolExecutor(args.workers) as pool:
        for file in groups:
            if file.name in results:
                continue
            with gzip.open(file, "rt", encoding="utf8") as f:
                d = json.load(f)
            resolved = list(pool.map(replay_one, d["trajectories"]))
            results[file.name] = resolved
            save(path, results)
            print(file.name, sum(r["solved"] for r in resolved), "solved",
                  sum(r["matched"] for r in resolved), "/", len(resolved), "matched", flush=True)
    all_results = [r for v in results.values() for r in v]
    probes = [s for r in all_results for s in r["probes"]]
    print(f"{len(all_results)} final states, {len(probes)} probe states, {time.monotonic()-start:.2f}s in this invocation")
    if not all(r["matched"] for r in all_results+probes):
        raise RuntimeError(f"replay mismatch in {path}")


if __name__ == "__main__":
    main()

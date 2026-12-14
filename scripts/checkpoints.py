"""Download final-first, verify remote and local SHA256, then audit PEFT identities offline.

MILE_SSH contains the ssh command and destination only, with no remote command.
The offline mode reads previously saved manifests. No optimizer state is unpickled.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import time
from audit import ROOT, digest_adapter, dump, read


FILES = ["adapter_config.json", "adapter_model.safetensors", "audit.json", "optim.pt"]


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(2 ** 20), b""):
            h.update(block)
    return h.hexdigest()


def allowed(seconds):
    if not os.getenv("MILE_STOP_AT"):
        return seconds
    end = dt.datetime.fromisoformat(os.environ["MILE_STOP_AT"])
    remaining = (end - dt.datetime.now(dt.timezone.utc)).total_seconds()
    if remaining < 60:
        raise TimeoutError("Transfer deadline reached")
    return min(seconds, remaining - 10)


def remote(command, output=subprocess.PIPE, timeout=180):
    prefix = shlex.split(os.environ["MILE_SSH"])
    root = shlex.quote(os.environ.get("MILE_WORKDIR", "/root/autodl-tmp/mile"))
    return subprocess.run([*prefix, f"cd {root} && {command}"], stdout=output, check=True,
                          timeout=allowed(timeout), stdin=subprocess.DEVNULL).stdout


def index(run, steps, offline):
    dest = ROOT / "results" / run / "checksums.json"
    paths = [f"{s['checkpoint']}/{name}" for s in steps for name in FILES]
    if offline:
        recorded = read(dest)
        return {p:recorded[p] for p in paths}
    data = remote("sha256sum " + " ".join(paths), timeout=40).decode()
    checks = {path:digest for digest, path in (line.split() for line in data.splitlines())}
    if set(checks) != set(paths) or not all(re.fullmatch("[0-9a-f]{64}", h) for h in checks.values()):
        raise RuntimeError("Remote checksum manifest incomplete")
    dest.parent.mkdir(exist_ok=True, parents=True)
    recorded = read(dest) if dest.exists() else {}
    for p, h in checks.items():
        if h != recorded.get(p,h):
            raise RuntimeError(f"Remote checkpoint changed since first verification: {p}")
    dump(dest, {**recorded, **checks})
    return checks


def transfer(src, dest, expected, offline):
    if dest.exists() and sha256(dest) == expected:
        return
    if offline:
        raise RuntimeError(f"Missing or corrupt checkpoint file {dest}")
    dest.parent.mkdir(exist_ok=True, parents=True)
    part = dest.with_name(dest.name + ".downloading")
    for attempt in range(4):
        try:
            offset = part.stat().st_size if part.exists() else 0
            if offset and sha256(part) == expected:
                offset = -1
            if offset >= 0:
                with part.open("ab") as f:
                    remote(f"tail -c +{offset+1} -- " + shlex.quote(src), output=f, timeout=600)
            if sha256(part) != expected:
                # A successfully closed stream with a wrong hash needs a clean retry.
                part.unlink()
                raise ValueError("Checksum mismatch")
            if dest.exists() and dest.stat().st_size:
                raise FileExistsError(f"Refusing to replace a nonempty file with a different hash: {dest}")
            part.replace(dest)
            return
        except (ValueError, subprocess.SubprocessError):
            if attempt == 3:
                raise
            time.sleep(2 * (attempt+1))


def verify(run, offline, final):
    if not re.fullmatch(r"[a-z0-9_-]+",run):
        raise ValueError(run)
    history = read(ROOT / "runs" / run / "train.json")
    steps = [r for r in history if "checkpoint" in r]
    if not steps:
        raise RuntimeError("No trained policy")
    for i, r in enumerate(steps,1):
        assert r["checkpoint"] == f"runs/{run}/step-{i:03d}"
    if final:
        steps = steps[-1:]
    checks = index(run, steps, offline)
    for r in reversed(steps):
        src = r["checkpoint"]
        dest = ROOT / "artifacts" / run / Path(src).name
        for name in FILES:
            key = f"{src}/{name}"
            transfer(key, dest / name, checks[key], offline)
        audit = read(dest / "audit.json")
        assert audit == r["audit"]
        assert digest_adapter(dest / "adapter_model.safetensors") == (audit["policy"],audit["trainable"])
        cfg = read(dest / "adapter_config.json")
        assert cfg["task_type"] == "CAUSAL_LM" and cfg["r"] == 8 and cfg["lora_alpha"] == 16
        assert set(cfg["target_modules"]) == {"q_proj","v_proj","k_proj","o_proj","in_proj_qkv","out_proj"}
        print(run, dest.name, "4 files and adapter verified", audit["policy"][:12], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--final", action="store_true")
    a = parser.parse_args()
    for run in a.runs:
        verify(run, a.offline, a.final)

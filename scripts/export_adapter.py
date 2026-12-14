"""Package verified adapter-only weights for use with an explicit text-model path."""
from __future__ import annotations

import argparse
from pathlib import Path
import json
import zipfile

from audit import ROOT, read, digest_adapter
from checkpoints import sha256
from model import REV


def export(run):
    root = ROOT/"artifacts"
    target = root/"exports"
    target.mkdir(parents=True,exist_ok=True)
    last = [r for r in read(ROOT/"runs"/run/"train.json") if "checkpoint" in r][-1]
    checkpoint = root/run/Path(last["checkpoint"]).name
    keys = ("adapter_config.json", "adapter_model.safetensors", "audit.json")
    hashes = read(ROOT/"results"/run/"checksums.json")
    for key in keys:
        assert sha256(checkpoint/key) == hashes[last["checkpoint"]+"/"+key]
    audit = read(checkpoint/"audit.json")
    assert audit == last["audit"]
    assert digest_adapter(checkpoint/keys[1]) == (audit["policy"],audit["trainable"])
    manifest = dict(run=run, step=audit["step"], model="Qwen/Qwen3.5-4B", revision=REV,
        architecture="Qwen3_5ForCausalLM",policy=audit["policy"],config=read(ROOT/"runs"/run/"config.json"),
        sha256={k:sha256(checkpoint/k) for k in keys})
    path = target/f"{run}-step-{audit['step']:03d}.zip"
    tmp = path.with_suffix(".temp")
    with zipfile.ZipFile(tmp, "w") as z:
        for key in keys:
            z.writestr(zipfile.ZipInfo(key), (checkpoint/key).read_bytes())
        z.writestr(zipfile.ZipInfo("manifest.json"),json.dumps(manifest,indent=2)+"\n")
    with zipfile.ZipFile(tmp) as z:
        assert z.testzip() is None and len(z.namelist()) == 4
    tmp.replace(path)
    print(path.relative_to(ROOT), sha256(path))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("runs",nargs="+")
    for name in p.parse_args().runs:
        export(name)

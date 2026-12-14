"""Measure differences in the effective LoRA weight update, without materializing a dense matrix."""
from __future__ import annotations
import argparse
import math
import struct
import json
from pathlib import Path
import numpy as np
from audit import ROOT, read, dump, digest_adapter
from compare import write_csv


def arrays(path, expected):
    assert digest_adapter(path)[0] == expected
    with path.open("rb") as f:
        n, = struct.unpack("<Q", f.read(8))
        meta = json.loads(f.read(n))
        meta.pop("__metadata__", None)
        buf = f.read()
    data = {}
    for name, spec in meta.items():
        start, end = spec["data_offsets"]
        assert spec["dtype"] == "F32"
        data[name] = np.frombuffer(buf, dtype="<f4", offset=start, count=(end-start)//4).reshape(spec["shape"])
    return data


def factors(run, row):
    cwd = ROOT / "artifacts" / run / Path(row["checkpoint"]).name
    cfg = read(cwd / "adapter_config.json")
    assert (cfg["r"],cfg["lora_alpha"]) == (8,16)
    assert not any(cfg.get(k) for k in ("use_rslora","use_dora","fan_in_fan_out"))
    assert cfg["init_lora_weights"] is True
    mult = cfg["lora_alpha"] / cfg["r"]
    raw = arrays(cwd/"adapter_model.safetensors", row["audit"]["policy"])
    pairs = {}
    for name, a in raw.items():
        if name.endswith(".lora_A.weight"):
            key = name.removesuffix(".lora_A.weight")
            b = raw[key+".lora_B.weight"]
            assert b.shape[1] == a.shape[0] == cfg["r"]
            pairs[key] = (a.astype("float64"), mult*b.astype("float64"))
    assert len(pairs)*2 == len(raw)
    return pairs


def product(x, y):
    """Frobenius inner product of two scaled BA matrices, using only r by r intermediates."""
    a, b = x
    c, d = y
    return float(np.sum((b.T @ d) * (a @ c.T)))


def compare_factors(x, y):
    assert x.keys() == y.keys()
    a2 = math.fsum(product(v,v) for v in x.values())
    b2 = math.fsum(product(v,v) for v in y.values())
    cross = math.fsum(product(v,y[k]) for k,v in x.items())
    assert a2 > 0 and b2 > 0
    return dict(norm_full=math.sqrt(a2),norm_noback=math.sqrt(b2),
                cosine=cross/math.sqrt(a2*b2),distance=math.sqrt(max(0,a2+b2-2*cross)),
                relative_to_full=math.sqrt(max(0,a2+b2-2*cross)/a2))


def compare(full, other):
    doc = ROOT/"results"/("ablation-"+full)
    check = read(doc/"comparison.json")
    assert check["config_delta"] == {"lam":[0.2,0]}
    histories = [[r for r in read(ROOT/"runs"/part/"train.json") if "audit" in r] for part in (full,other)]
    rows = []
    for i,(a,b) in enumerate(zip(*histories),1):
        assert a["audit"]["step"] == b["audit"]["step"] == i
        if i==1:
            assert a["policy"] == b["policy"] == check["initial"]
            assert a["task"] == b["task"] == check["first_update"]["task"]
        x,y = factors(full,a),factors(other,b)
        rows.append(dict(step=i,task_full=a["task"],task_noback=b["task"],modules=len(x),
                         **compare_factors(x,y)))
    assert rows and len(rows) == min(map(len,histories))
    write_csv(doc/"effective-deltas.csv", rows)
    dump(doc/"effective-deltas.json", dict(first=rows[0],last_aligned=rows[-1],
         identical_first_inputs=check["first_update"]["input_matches"]==check["first_update"]["steps"]))
    print(full,other,"matched steps",len(rows),
          "first and last normalized distance",*[round(r["relative_to_full"],6) for r in (rows[0],rows[-1])])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("full")
    ap.add_argument("other")
    a = ap.parse_args()
    compare(a.full,a.other)

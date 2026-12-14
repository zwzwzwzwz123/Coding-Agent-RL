"""Check text architecture, FLA, LoRA gradients and the protocol before renting extended time."""
import json
import os
from pathlib import Path
from transformers import AutoConfig, AutoTokenizer, Qwen3_5ForCausalLM
import torch
from .worker import Actor, BASE


def main():
    import tempfile
    with tempfile.TemporaryDirectory(prefix="preflight-") as path:
        from . import worker
        cfg = AutoConfig.from_pretrained(BASE).text_config
        cfg.num_hidden_layers = 4
        cfg.layer_types = cfg.layer_types[:4]
        torch.manual_seed(42)
        m = Qwen3_5ForCausalLM(cfg).to(torch.bfloat16)
        m.save_pretrained(path)
        del m
        t = AutoTokenizer.from_pretrained(BASE)
        t.save_pretrained(path)
        worker.BASE = path
        a = Actor()
        print(a.status(), flush=True)
        x = a.sample([[dict(role="user",content="hello")], [dict(role="user",content="Hello "*115)]],
                     temperature=1., seed=42, context=1024, max_new=5)
        for i,s in enumerate(x):
            s["advantage"] = [-1, 1][i]
        print(a.update(x, str(Path(path) / "adapter")), flush=True)


if __name__ == "__main__":
    main()

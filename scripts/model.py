"""Download and/or validate the exact text-model artifacts used by the worker."""
import argparse
import hashlib
from pathlib import Path
import subprocess

REV = "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"
CHECKSUMS = {
    "config.json": "ddc63e1c717afa86c865bb5e01313d89d72bb53b97ad4a8a03ba8510c0621670",
    "tokenizer.json": "5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42",
    "tokenizer_config.json": "316230d6a809701f4db5ea8f8fc862bc3a6f3229c937c174e674ff3ca0a64ac8",
    "chat_template.jinja": "a4aee8afcf2e0711942cf848899be66016f8d14a889ff9ede07bca099c28f715",
    "model.safetensors.index.json": "cf3f798ee02ba45f9622aa8892a47369ab667d0afbf154ee7c2212de42e6302d",
    "model.safetensors-00001-of-00002.safetensors": "26a93f066e1916adb13453dae5a0c707c0fbc71299ed98779571a907b8e74c61",
    "model.safetensors-00002-of-00002.safetensors": "cb544bd9bfae93dc59b0f22b292f5933573854a7f9b97835c67060d7d910e188",
}
if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--check", action="store_true")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--tokenizer-only", action="store_true", help="Only the four files needed by scripts/tokens.py")
    group.add_argument("--metadata-only", action="store_true", help="Check config, tokenizer, template, and weight index without loading weight shards")
    p.add_argument("--source", choices=["hf", "modelscope"], default="hf")
    p.add_argument("--dir", default="models/Qwen3.5-4B", type=Path)
    a = p.parse_args()
    a.dir.mkdir(parents=True, exist_ok=True)
    base = ("https://huggingface.co/Qwen/Qwen3.5-4B/resolve/"+REV if a.source=="hf" else
            "https://modelscope.cn/models/Qwen/Qwen3.5-4B/resolve/master")
    for f, expected in CHECKSUMS.items():
        if a.tokenizer_only and f not in {"config.json","chat_template.jinja","tokenizer.json","tokenizer_config.json"}:
            continue
        if a.metadata_only and f.endswith(".safetensors"):
            continue
        path = a.dir / f
        download = not path.is_file() and not a.check
        src = a.dir / (f + ".partial") if download else path
        if download:
            subprocess.run(["curl", "-fsSL", "-C", "-", "--retry", "5", "-o", str(src), base + "/" + f], check=True)
        h = hashlib.sha256()
        with src.open("rb") as fp:
            for b in iter(lambda: fp.read(4*1024*1024), b""):
                h.update(b)
        if h.hexdigest() != expected:
            raise RuntimeError(f"Failed SHA256: {f}")
        if download:
            src.replace(path)
        print(expected, f, flush=True)

"""Independently retokenize every historical conversation, including tool feedback."""
from __future__ import annotations
from collections import Counter
import argparse
from pathlib import Path

from audit import ROOT, read, dump, trace
from checkpoints import sha256
from model import CHECKSUMS


def verify(tok, run, phase):
    source = ROOT/"runs"/run
    dest = ROOT/"results"/run
    dest.mkdir(parents=True, exist_ok=True)
    cfg = read(source/"config.json")
    counts = Counter()
    end = {tok.convert_tokens_to_ids(k) for k in ("<|im_end|>", "<|endoftext|>")}
    for row in read(source/(phase+".json")):
        if "environment_error" in row:
            continue
        group = trace(source/(row["name"]+".json.gz"))
        task = read(ROOT/"data/raw"/(row["task"]+".json"))
        inputs = outputs = 0
        for attempt in group["trajectories"]:
            msgs = attempt["messages"]
            assert msgs[0]["role"] == "system" and msgs[1]["role"] == "user"
            assert task["problem_statement"][:4800] in msgs[1]["content"]
            assert len(msgs) == 2 + 2 * len(attempt["steps"])
            assert all(secret not in m["content"] for secret in (task["patch"],task["test_patch"]) if secret for m in msgs)
            for turn, step in enumerate(attempt["steps"]):
                n = 2+turn*2
                assert msgs[n] == {"role":"assistant","content":step["text"]}
                assert msgs[n+1]["role"] == "user" and msgs[n+1]["content"].startswith(step["observation"])
                text = tok.apply_chat_template(msgs[:n], tokenize=False, add_generation_prompt=True, enable_thinking=False)
                ids = tok.encode(text, add_special_tokens=False)
                assert ids == step["prompt_ids"], (row["name"],turn,"prompt")
                y = step["output_ids"]
                assert tok.decode(y, skip_special_tokens=True, clean_up_tokenization_spaces=False) == step["text"]
                assert not (set(y[:-1]) & end) and (y[-1] not in end) == step["truncated"]
                assert len(y)<=cfg["max_new"] and len(ids)+len(y)<=cfg["context"]
                assert step["policy"] == row["policy"] and step["sample_seed"] == row["seed"] + turn
                counts["turns"]+=1
                counts["max_prompt"] = max(counts["max_prompt"], len(ids))
                counts["max_reply"] = max(counts["max_reply"], len(y))
                inputs += len(ids)
                outputs += len(y)
        assert outputs == row["summary"]["generated"]
        counts["groups"] += 1
        counts["prompt_tokens"] += inputs
        counts["generated_tokens"] += outputs
        if "checkpoint" in row:
            assert inputs == row["audit"]["masked_prompt_tokens"]
            assert outputs == row["audit"]["trained_tokens"]
            counts["update_masked_tokens"] += inputs
            counts["update_reply_tokens"] += outputs
    dump(dest/(phase+"-tokens.json"), dict(counts))
    print(run, phase, dict(counts), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("runs",nargs="+")
    p.add_argument("--model", type=Path,default=ROOT/"models/Qwen3.5-4B")
    args = p.parse_args()
    for f in ("config.json","tokenizer.json","tokenizer_config.json","chat_template.jinja"):
        assert sha256(args.model/f) == CHECKSUMS[f]
    from transformers import AutoTokenizer
    tokenizer = AutoTokenizer.from_pretrained(args.model,local_files_only=True,padding_side="left")
    for name in args.runs:
        for file in sorted((ROOT/"runs"/name).glob("*.json")):
            if file.stem not in ("config","split"):
                verify(tokenizer, name, file.stem)

"""Load the experiment's precise text architecture with PEFT and optionally emit one action."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from audit import ROOT, digest_adapter, read


def main():
    p = argparse.ArgumentParser()
    p.add_argument("checkpoint", type=Path)
    p.add_argument("--base", type=Path,default=Path("models/Qwen3.5-4B"))
    p.add_argument("--demo", action="store_true")
    args = p.parse_args()
    import torch
    from transformers import AutoTokenizer, Qwen3_5ForCausalLM
    from peft import PeftModel, get_peft_model_state_dict
    sys.path.insert(0, str(ROOT))
    from mile.worker import digest
    audit = read(args.checkpoint/"audit.json")
    assert digest_adapter(args.checkpoint/"adapter_model.safetensors") == (audit["policy"],audit["trainable"])
    base, loading = Qwen3_5ForCausalLM.from_pretrained(args.base, dtype=torch.bfloat16, device_map={"":0},
        attn_implementation="sdpa", local_files_only=True,output_loading_info=True)
    assert not loading.get("missing_keys") and not loading.get("mismatched_keys")
    model = PeftModel.from_pretrained(base,args.checkpoint,is_trainable=False,local_files_only=True).eval()
    policy = digest(get_peft_model_state_dict(model))
    assert policy == audit["policy"], (policy, audit["policy"])
    tok = AutoTokenizer.from_pretrained(args.base,local_files_only=True)
    messages = [{"role":"system","content":"Reply with one JSON tool call, using search, read_file or submit."},
                {"role":"user","content":"Find the definition of class Parser. Use search with the query argument."}]
    text = tok.apply_chat_template(messages,tokenize=False,add_generation_prompt=True,enable_thinking=False)
    x = tok(text,add_special_tokens=False,return_tensors="pt").to(model.device)
    with torch.inference_mode():
        logits = model(**x,use_cache=False,logits_to_keep=1).logits[0,-1].float()
        with model.disable_adapter():
            initial = model(**x,use_cache=False,logits_to_keep=1).logits[0,-1].float()
        delta = (logits-initial).abs().mean().item()
        assert torch.isfinite(logits).all() and delta > 0
        result = dict(policy=policy, step=audit["step"],mean_absolute_logit_delta=delta)
        if args.demo:
            y = model.generate(**x,max_new_tokens=80,do_sample=False,disable_compile=True,
                               pad_token_id=tok.pad_token_id)
            result["example"] = tok.decode(y[0,x["input_ids"].shape[1]:],skip_special_tokens=True)
    print(json.dumps(result))


if __name__ == "__main__":
    main()

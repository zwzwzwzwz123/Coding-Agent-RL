"""Single GPU text-only Qwen3.5 LoRA actor. Protocol is JSON Lines over stdin/stdout."""
from __future__ import annotations
import contextlib
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time
import traceback

import torch
from torch.nn import functional as F
from transformers import AutoTokenizer, Qwen3_5ForCausalLM
from peft import LoraConfig, get_peft_model, get_peft_model_state_dict, set_peft_model_state_dict
from safetensors.torch import load_file

DEVICE = "cuda:0"
BASE = os.environ.get("MODEL_PATH", "models/Qwen3.5-4B")


def report(message):
    print(message, file=sys.stderr, flush=True)


def digest(tensors):
    h = hashlib.sha256()
    for name, p in sorted(tensors.items()):
        h.update(name.encode() + p.detach().contiguous().view(torch.uint8).cpu().numpy().tobytes())
    return h.hexdigest()


def clipped_objective(logp, old, ref, weight, kl):
    ratio = (logp - old).clamp(-16, 16).exp()
    objective = torch.minimum(ratio * weight, ratio.clamp(0.80, 1.28) * weight)
    d = (ref - logp).clamp(-16, 16)
    k3 = d.exp() - d - 1
    loss = -objective + kl * k3
    return loss, k3, ratio


class Actor:
    def __init__(self):
        torch.manual_seed(42)
        torch.set_num_threads(4)
        self.tok = AutoTokenizer.from_pretrained(BASE, local_files_only=True, padding_side="left")
        base, info = Qwen3_5ForCausalLM.from_pretrained(BASE, dtype=torch.bfloat16, device_map={"": 0},
            attn_implementation="sdpa", local_files_only=True, output_loading_info=True)
        if info.get("missing_keys") or info.get("mismatched_keys"):
            raise RuntimeError(f"Unloaded language weights: {str(info)[:1200]}")
        cfg = LoraConfig(task_type="CAUSAL_LM", r=8, lora_alpha=16, lora_dropout=0.0, bias="none",
                         target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "out_proj"])
        self.model = get_peft_model(base, cfg)
        self.params = [p for p in self.model.parameters() if p.requires_grad]
        assert self.params and all(p.dtype == torch.float32 for p in self.params)
        self.initial = self.state()
        self.reset()
        self.eos = [self.tok.convert_tokens_to_ids("<|im_end|>"), self.tok.convert_tokens_to_ids("<|endoftext|>")]
        self.model.eval()

    def state(self):
        return {k: p.detach().cpu().clone() for k, p in get_peft_model_state_dict(self.model).items()}

    def reset(self, checkpoint=None, lr=1e-5, resume=False):
        state = load_file(str(Path(checkpoint) / "adapter_model.safetensors")) if checkpoint else self.initial
        if set(state) != set(self.initial):
            raise RuntimeError("unexpected adapter keys")
        set_peft_model_state_dict(self.model, state)
        self.opt = torch.optim.AdamW(self.params, lr=lr, weight_decay=0.0, eps=1e-8)
        self.step = 0
        if checkpoint:
            self.step = json.loads((Path(checkpoint) / "audit.json").read_text())["step"]
            if resume:
                self.opt.load_state_dict(torch.load(Path(checkpoint) / "optim.pt", weights_only=True, map_location=DEVICE))
        self.policy = digest(self.state())
        assert digest(state) == self.policy
        self.model.eval()
        return self.status()

    def status(self):
        return {"policy": self.policy, "step": self.step, "base": BASE, "trainable": sum(p.numel() for p in self.params),
                "gpu": torch.cuda.get_device_name(), "torch": torch.__version__,
                "peak_gib": round(torch.cuda.max_memory_allocated() / 2**30, 3)}

    def encode(self, messages):
        text = self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        return self.tok.encode(text, add_special_tokens=False)

    @torch.inference_mode()
    def sample(self, messages, temperature, seed, max_new, context):
        start = time.monotonic()
        ids = [self.encode(m) for m in messages]
        batch = [None] * len(ids)
        ix = [i for i, x in enumerate(ids) if len(x) + max_new <= context]
        for i, x in enumerate(ids):
            if i not in ix:
                batch[i] = {"limit": True, "prompt_len": len(x)}
        if not ix:
            return batch
        width = max(len(ids[i]) for i in ix)
        pad = self.tok.pad_token_id
        x = torch.tensor([[pad] * (width - len(ids[i])) + ids[i] for i in ix], device=DEVICE)
        attn = torch.tensor([[0] * (width - len(ids[i])) + [1] * len(ids[i]) for i in ix], device=DEVICE)
        torch.manual_seed(seed)
        self.model.eval()
        out = self.model.generate(input_ids=x, attention_mask=attn, max_new_tokens=max_new, use_cache=True,
            temperature=temperature, top_k=20, top_p=0.95, do_sample=True, pad_token_id=pad,
            eos_token_id=self.eos, return_dict_in_generate=False, disable_compile=True)
        generated = out[:, width:].tolist()
        elapsed = time.monotonic() - start
        for i, y in zip(ix, generated):
            eos = next((j for j, token in enumerate(y) if token in self.eos), None)
            if eos is not None:
                y = y[:eos+1]
            batch[i] = dict(text=self.tok.decode(y, skip_special_tokens=True, clean_up_tokenization_spaces=False),
                            prompt_ids=ids[i], output_ids=y, policy=self.policy, sample_seed=seed,
                            sample_seconds=round(elapsed, 4), truncated=eos is None)
        report(f"sample {len(ix)} x {width}+{max(map(len, generated))} in {elapsed:.2f}s")
        return batch

    def logp(self, item):
        # Only the response suffix contributes. No labels from prompts, observations or padding.
        y = item["output_ids"]
        seq = item["prompt_ids"] + y
        x = torch.tensor([seq], dtype=torch.long, device=DEVICE)
        logits = self.model(input_ids=x[:, :-1], use_cache=False, logits_to_keep=len(y)).logits[0].float()
        assert logits.shape[0] == len(y) and len(item["prompt_ids"]) > 0
        return -F.cross_entropy(logits, x[0, -len(y):], reduction="none")

    def update(self, items, checkpoint, epochs=2, kl=0.001):
        start = time.monotonic()
        if any(s["policy"] != self.policy for s in items) or digest(self.state()) != self.policy:
            raise RuntimeError("stale rollout")
        if not items or not all(s["output_ids"] and math.isfinite(s["advantage"]) for s in items):
            raise ValueError("empty or invalid policy data")
        dst = Path(checkpoint)
        if dst.exists():
            raise RuntimeError("checkpoint already exists")
        prev = self.policy
        before = self.state()
        torch.cuda.reset_peak_memory_stats()
        self.model.eval()
        tokens = sum(len(s["output_ids"]) for s in items)
        with torch.no_grad():
            old = [self.logp(s) for s in items]
            if self.step:
                with self.model.disable_adapter():
                    ref = [self.logp(s) for s in items]
            else:
                ref = old
        report(f"old logprobs {len(items)} turns, {tokens} generated tokens, {time.monotonic()-start:.2f}s")
        history = []
        for epoch in range(epochs):
            self.opt.zero_grad(set_to_none=True)
            totals = torch.zeros(5, device=DEVICE, dtype=torch.float64)
            for j, s in enumerate(items):
                current = self.logp(s)
                loss, k3, ratio = clipped_objective(current, old[j], ref[j], s["advantage"], kl)
                (loss.sum() / tokens).backward()
                with torch.no_grad():
                    totals += torch.stack([loss.sum(), k3.sum(), ((ratio < .8) | (ratio > 1.28)).sum(),
                                            (current - old[j]).abs().sum(), ratio.sum()])
            norm = torch.nn.utils.clip_grad_norm_(self.params, 1.0, error_if_nonfinite=True)
            if norm.item() == 0:
                raise RuntimeError("zero norm")
            self.opt.step()
            losses = (totals / tokens).tolist()
            history.append(dict(epoch=epoch+1, grad_norm=norm.item(), loss=losses[0], kl=losses[1],
                                clipped_fraction=losses[2], mean_abs_logp_delta=losses[3], ratio_mean=losses[4]))
            report(f"optimizer {history[-1]}")
        self.opt.zero_grad(set_to_none=True)
        after = self.state()
        self.policy = digest(after)
        self.step += 1
        l2 = math.sqrt(sum((after[k] - before[k]).square().sum().item() for k in before))
        with torch.no_grad():
            post = self.logp(items[0])
            prob_delta = (post - old[0]).abs().mean().item()
        if prev == self.policy or not math.isfinite(l2) or l2 == 0:
            raise RuntimeError("unchanged or invalid parameters")
        stats = {**self.status(), "policy_before":prev, "weight_delta_l2":l2, "probe_logp_delta":prob_delta,
                 "masked_prompt_tokens":sum(len(s["prompt_ids"]) for s in items),
                 "trained_tokens":tokens, "turns":len(items), "epochs":history,
                 "seconds":round(time.monotonic()-start, 4)}
        staging = dst.with_name(dst.name + f".writing-{os.getpid()}")
        staging.mkdir(parents=True)
        self.model.save_pretrained(staging, safe_serialization=True, save_embedding_layers=False)
        torch.save(self.opt.state_dict(), staging / "optim.pt")
        (staging / "audit.json").write_text(json.dumps(stats, indent=2))
        assert digest(load_file(str(staging / "adapter_model.safetensors"))) == self.policy
        staging.rename(dst)
        # Force a real adapter reload and verify the sampling actor's distribution.
        self.reset(checkpoint=dst, resume=True)
        with torch.no_grad():
            difference = (self.logp(items[0]) - post).abs().max().item()
        if difference > 0.002:
            raise RuntimeError(f"reload logp mismatch: {difference}")
        stats["max_reload_logp_error"] = difference
        (dst / "audit.json").write_text(json.dumps(stats, indent=2))
        return stats


def main():
    with contextlib.redirect_stdout(sys.stderr):
        actor = Actor()
    print(json.dumps({"ok":actor.status()}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            cmd = req.pop("op")
            if cmd == "exit":
                return
            if cmd not in {"sample", "update", "reset", "status"}:
                raise ValueError(cmd)
            with contextlib.redirect_stdout(sys.stderr):
                result = getattr(actor, cmd)(**req)
            print(json.dumps({"ok":result}, ensure_ascii=True, allow_nan=False), flush=True)
        except Exception:
            traceback.print_exc()
            print(json.dumps({"error":traceback.format_exc()}), flush=True)
            return


if __name__ == "__main__":
    main()

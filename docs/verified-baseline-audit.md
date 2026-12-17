# Verified-v1 base reuse audit

**Recorded:** 2026-12-16 21:53 China Standard Time
**Study:** `pool-v2-1-verified-v1`

## Corrected revision interpretation

The `matching_mile_commit` column in `results/scale-evidence/launches.csv` identifies the root project's `mile/*.py` source snapshot. It does not identify the SWE-MILE upstream checkout. The historical base launch maps to root project commit `4fe33bcf72cd7151edad9ff708e9e09861476456`. Reading `mile/upstream.py` from that commit shows the pinned upstream revision `346d85233c698227d320e3d14e9fe9df65e223ee`, which is the same revision in the verified-v1 protocol and current `SWE-MILE` checkout. The earlier check looked for the root commit in the separate SWE-MILE Git repository, which caused the false mismatch.

All 13 `mile/*.py` hashes recorded by the historical base launch match the current project files. The current upstream checkout resolves to `346d85233c698227d320e3d14e9fe9df65e223ee`. Its apparent WSL changes disappear under the same `core.autocrlf=true` and `core.filemode=false` normalization used by `verified_controller.py`.

## Evaluation conditions and environment

- `baseline-reuse-validation.json` records successful trace validation for both panels. The 32-task main panel has 128 attempts and 17 successes. The separate 9-task reserve panel has 36 attempts and 1 success. Both use policy `eb617f2efd700f1474fda3b0ba3951fbffe4553d9bd6a6be0b3b8772a40a68dc`.
- The base and current evaluation configurations use the same task order, evaluation seeds, four attempts per task, 15 turns, 10,240 context tokens, 768 generated tokens, and temperature 0.6. The saved trace comparison confirms prompt equality. The current initial model identity matches the historical base policy. The model is `Qwen/Qwen3.5-4B` at revision `851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`.
- The retained WSL cache inventory compares the historical `swe-mile-scale` environment and the current `swe-mile-next` environment. Their test `deps` trees share 21,362 identical files; the only difference is an additional compiled `.pyc` file in `swe-mile-next`. The `bwrap` and system Python entries match. The controller `tools-deps` source payloads match; remaining differences are compiled `.pyc` files and `tomli` distribution metadata. Both caches report Python 3.10.12.
- A focused check after the archive timestamp found no new or modified files in the current `swe-mile-next/deps` tree and no changed non-`.pyc` files in `tools-deps`. Replaying the archived per-file hashes in the project fingerprint traversal produces the locked `swe-mile-next` dependency-tree SHA256 `33a08b4283ac27100b3d48caa8d7108566e7ac26c6b3725a1fb629e2cfd497e8`. The comparable historical scale tree digest is `8c5baa1475869f4caaec6a4dafd831c9fcd61d609b763e71782bb3a71f266f91`; its difference is accounted for by the single `.pyc` file noted above.
- The recovered model-worker environment records `transformers 5.8.0`, `peft 0.19.1`, `accelerate 1.16.0`, and `safetensors 0.8.0`. A read-only check on the current instance reports the same versions, Python 3.12.3, PyTorch 2.8.0+cu128, and RTX 6000D. The historical base event also records PyTorch 2.8.0+cu128 and RTX 6000D.
- Repository isolation was checked from task manifests and task metadata. The 200 training tasks cover 64 repositories. There are no repository overlaps with the 32-task main evaluation (15 repositories), 9-task reserve evaluation (7 repositories), or 9-task development set (5 repositories).

The old trajectory objects do not carry an inline environment fingerprint. The source revision, archived dependency inventory, worker package metadata, model identity, launch configuration, and saved trace checks provide external evidence for reuse under the frozen plan.

## Decision

Reuse `runs/scale-full/base.json` and `runs/scale-reserve/base.json` as specified by the frozen evaluation plan. Keep their original traces, summaries, and audit records unchanged. No additional base run is needed. The evaluation queue compares those verified base results with the two trained arms and retains the original main and reserve panels separately.

The [redacted plan](../results/pool-v2-1-verified-v1/evaluation-plan.public.json) lists the locked evaluation settings. The frozen original is retained in the local archive.

The frozen evaluation plan hash is `9f91a4eaa4a47ed9d2fc65ca7e6961c55c1608a77d96823e2f7a643d6f205147`. The structured audit is `results/pool-v2-1-verified-v1/evaluation-plan.addendum.json`; the checked queue is `scripts/verified_eval_queue.sh`.

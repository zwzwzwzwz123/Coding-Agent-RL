#!/usr/bin/env bash
# Run in the remote project directory. All protocol messages use standard streams.
set -euo pipefail
export PATH="$PWD/venv/bin:/root/miniconda3/bin:$PATH"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_PROGRESS_BARS=1
export OMP_NUM_THREADS=4 TOKENIZERS_PARALLELISM=false
export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export MODEL_PATH="${MODEL_PATH:-models/Qwen3.5-4B}"
if [[ -n "${1:-}" ]]; then
    seconds=$(( $(date -d "$1" +%s) - $(date +%s) ))
    [[ "$seconds" -gt 0 ]] || exit 124
    exec timeout -k 10s "$seconds" python -u -m mile.worker
fi
exec python -u -m mile.worker

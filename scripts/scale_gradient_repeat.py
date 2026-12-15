"""Preserve independent read-only reruns of the frozen first-update probe.

The original gradient.json is intentionally immutable. This diagnostic repeats
the same hashed input and remote probe in a new timestamped directory, reports
the original 1e-4 audit criterion without relaxing it, and never steps an
optimizer.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import math
from pathlib import Path

from audit import ROOT
from checkpoints import sha256
from scale_gradient import build_request, execute
from scale_plan import lock_json


def inspect_result(design: dict, raw: bytes, epochs: dict, result: dict) -> dict:
    """Check identity and internal math while exposing the untouched strict audit."""
    assert result["updated"] is False
    assert result["input_sha256"] == design["input_sha256"]
    assert result["worker_sha256"] == design["worker_sha256"]
    assert result["status"]["policy"] == design["policy"]
    assert result["status"]["step"] == 0
    metrics = result["metrics"]
    for variant, metric in metrics.items():
        assert all(math.isfinite(metric[k]) for k in ("loss", "norm"))
        assert metric["norm"] > 0
    full_loss = metrics["full"]["loss"]
    assert abs(full_loss - metrics["duplicate"]["loss"]) < 1e-7
    residuals = {}
    strict_pass = {}
    for name in ("full", "noback"):
        loss_residual = metrics[name]["loss"] - epochs[name]["loss"]
        norm_residual = metrics[name]["norm"] - epochs[name]["grad_norm"]
        rel = abs(norm_residual) / abs(epochs[name]["grad_norm"])
        residuals[name] = dict(loss=loss_residual, grad_norm=norm_residual,
                               relative_grad_norm=rel)
        strict_pass[name] = abs(loss_residual) <= 1e-7 and rel <= 1e-4
    for name in ("noback", "near_only", "duplicate"):
        a, b = metrics["full"]["norm"], metrics[name]["norm"]
        distance = metrics[name]["distance"]
        assert math.isclose(distance / a, metrics[name]["relative_to_full"], abs_tol=1e-9)
        cosine = (a*a + b*b - distance*distance) / (2*a*b)
        assert math.isclose(cosine, metrics[name]["cosine"], abs_tol=1e-9)
    return dict(residuals=residuals, strict_original_tolerance_pass=strict_pass,
                optimizer_updated=result["updated"], status=result["status"],
                metrics=metrics)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=2)
    args = parser.parse_args()
    if args.repetitions < 1 or args.repetitions > 4:
        raise SystemExit("repetitions must be in 1..4")
    design, raw, epochs = build_request()
    frozen = json.loads((ROOT / "results/ablation-scale-full/gradient.json").read_text())
    assert frozen["design"] == design
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = ROOT / "results/ablation-scale-full/gradient-reruns" / stamp
    out.mkdir(parents=True, exist_ok=False)
    print(json.dumps(dict(design=design, repetitions=args.repetitions,
                          output=str(out.relative_to(ROOT))), ensure_ascii=False), flush=True)
    with (ROOT / "runs/.paired.lock").open("a") as paired, (ROOT / "runs/.guided.lock").open("a") as guided:
        for handle in (paired, guided):
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for i in range(1, args.repetitions + 1):
            started = dt.datetime.now(dt.timezone.utc).isoformat()
            path = out / f"attempt-{i:02d}.json"
            try:
                result = execute(raw)
                audit = inspect_result(design, raw, epochs, result)
                row = dict(attempt=i, started=started,
                           finished=dt.datetime.now(dt.timezone.utc).isoformat(),
                           design=design, result=result, audit=audit,
                           original_gradient_json_sha256=sha256(ROOT / "results/ablation-scale-full/gradient.json"))
            except Exception as exc:
                lock_json(path, dict(attempt=i, started=started,
                                     finished=dt.datetime.now(dt.timezone.utc).isoformat(),
                                     design=design, error=repr(exc)))
                raise
            lock_json(path, row)
            print(json.dumps(dict(attempt=i, path=str(path.relative_to(ROOT)),
                                  strict_original_tolerance_pass=audit["strict_original_tolerance_pass"],
                                  residuals=audit["residuals"],
                                  probe_repeat_delta={
                                      "full_vs_duplicate": result["metrics"]["duplicate"]["norm"] - result["metrics"]["full"]["norm"]
                                  }), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()

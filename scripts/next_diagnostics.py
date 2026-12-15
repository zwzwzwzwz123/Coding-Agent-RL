"""Separate candidate acquisition/environment failures from task qualification outcomes."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
import sys

from audit import ROOT, dump
from checkpoints import sha256
from compare import write_csv
from manifest import exclusion


MISSING_MODULE = re.compile(r"No module named ['\"]?([A-Za-z0-9_.-]+)")


def classify_failure(record: dict) -> dict:
    error = str(record.get("error", ""))
    checks = record.get("checks", [])
    diagnostic = "\n".join(str(check.get("diagnostic", "")) for check in checks)
    modules = sorted(set(MISSING_MODULE.findall(diagnostic)))
    combined = f"{error}\n{diagnostic}".lower()

    if error and any(name in error for name in ("HTTPError", "ChunkedEncodingError", "Timeout")):
        label = "archive-acquisition-failure"
    elif modules:
        label = "missing-dependency"
    elif re.search(r"permission denied|read-only file system|operation not permitted|bwrap", combined):
        label = "sandbox-or-permission-failure"
    elif re.search(r"memoryerror|out of memory|killed|timed out|no space left|resource temporarily unavailable", combined):
        label = "resource-failure"
    elif re.search(r"usageerror|conftestimportfailure|error collecting|pytest_cmdline_parse|importerror", combined):
        label = "collection-or-import-failure"
    elif checks and any(c.get("rc") not in (0, 1) for c in checks):
        label = "unresolved-test-execution-failure"
    else:
        # Includes failed base/gold/reset contracts. These are data-quality
        # outcomes, never difficulty labels from a base-model pilot.
        label = "tri-state-contract-failure"

    return dict(classification=label, modules=" ".join(modules), evidence=(error or diagnostic).replace("\n", " | ")[:360])


def classify(record: dict, second: dict | None = None, final: dict | None = None,
             sensitivity: bool = False) -> dict:
    """Classify only final two-pass qualifications as strict.

    A raw first-pass ``eligible`` flag means that one tri-state command passed.
    It does not include independent recheck or the slow-test exclusion.
    """
    reason = str(final.get("reason", "")) if final else ""
    if final is not None:
        eligible = str(final.get("eligible", "0")).lower() in ("1", "true")
        if eligible:
            return dict(classification="strict-qualified", modules="", evidence="")
        if sensitivity:
            return dict(classification="sensitivity-only", modules="", evidence=reason)
        if reason == "slow-tests":
            return dict(classification="slow-tests-excluded", modules="", evidence=reason)
        if reason == "gold-return-code":
            return dict(classification="reference-command-return-code", modules="", evidence=reason)
        if reason == "base-p2p":
            return dict(classification="baseline-p2p-failure", modules="", evidence=reason)
        if reason == "base-missing":
            return dict(classification="baseline-target-results-missing", modules="", evidence=reason)

    if record.get("eligible"):
        if second is None:
            return dict(classification="awaiting-independent-recheck", modules="", evidence="")
        if not second.get("eligible"):
            return dict(classification="independent-recheck-failure", modules="", evidence=
                        str(second.get("error", ""))[:360])
        durations = [c.get("duration", 0.0) for source in (record, second)
                     for c in source.get("checks", [])]
        mean_seconds = sum(durations) / len(durations) if durations else float("inf")
        if mean_seconds > 8:
            return dict(classification="slow-tests-excluded", modules="",
                        evidence=f"mean verification {mean_seconds:.4f}s exceeds 8s")
        return dict(classification="strict-qualified", modules="", evidence="")

    if reason:
        if reason == "base-p2p":
            return dict(classification="baseline-p2p-failure", modules="", evidence=reason)
        if reason == "base-missing":
            return dict(classification="baseline-target-results-missing", modules="", evidence=reason)
        if reason == "gold-return-code":
            return dict(classification="reference-command-return-code", modules="", evidence=reason)
        if reason == "slow-tests":
            return dict(classification="slow-tests-excluded", modules="", evidence=reason)
    return classify_failure(record)


def diagnose(batch: str) -> dict:
    folder = ROOT / "data/next" / batch / "first"
    recheck_folder = ROOT / "data/next" / batch / "recheck"
    output = ROOT / "results/next-pool"
    qualification_path = output / f"{batch}-qualification.csv"
    final_rows = {}
    if qualification_path.is_file():
        with qualification_path.open(newline="", encoding="utf8") as stream:
            final_rows = {row["task"]: row for row in csv.DictReader(stream)}
    sensitivity_ids = set()
    sensitivity_path = ROOT / "data/next/a-target-check/summary.json"
    if batch == "a" and sensitivity_path.is_file():
        sensitivity_ids = {row["task"] for row in json.loads(sensitivity_path.read_text(encoding="utf8"))["rows"]
                           if row.get("sensitivity_eligible")}
    rows = []
    for path in sorted(folder.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf8"))
        second_path = recheck_folder / path.name
        second = json.loads(second_path.read_text(encoding="utf8")) if second_path.is_file() else None
        final = final_rows.get(record.get("id", path.stem))
        item = classify(record, second, final, path.stem in sensitivity_ids)
        exclusion_reason = str(final.get("reason", "")) if final else ""
        if not final:
            exclusion_reason = ("" if item["classification"] == "strict-qualified" else
                                item["classification"] if record.get("eligible") else exclusion(record))
        rows.append(dict(task=record.get("id", path.stem), eligible=int(record.get("eligible", False)),
                         exclusion=exclusion_reason, classification=item["classification"],
                         missing_modules=item["modules"], source_sha256=sha256(path),
                         evidence=item["evidence"]))
    summary = dict(batch=batch, screened=len(rows),
                   first_pass_eligible=sum(r["eligible"] for r in rows),
                   strict_qualified=sum(r["classification"] == "strict-qualified" for r in rows),
                   sensitivity_candidates=sum(r["classification"] == "sensitivity-only" for r in rows),
                   awaiting_independent_recheck=sum(r["classification"] == "awaiting-independent-recheck" for r in rows),
                   classifications=Counter(r["classification"] for r in rows),
                   exclusions=Counter(r["exclusion"] for r in rows if r["exclusion"]))
    write_csv(output / f"{batch}-environment-diagnosis.csv", rows)
    dump(output / f"{batch}-environment-diagnosis.json", summary)
    print(summary, flush=True)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("batch")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+", args.batch):
        raise SystemExit("invalid batch name")
    diagnose(args.batch)


if __name__ == "__main__":
    main()

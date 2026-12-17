"""Targeted counterfactuals for ambiguous problem/test scope, in fresh offline copies.

Reuse only existing verified source hunks. Never alter an issue, reference, original
test suite, or reward. Supplemental public reproductions are diagnostic only.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import tempfile

from mile import sandbox
from mile.validity import contract_error
from pool_freeze import digest
from pool_local import ROOT, read, sha256, write_once
from v2_controller import enter
from v2_freeze import FINAL
from v2_limits import subset

# Original minus-line numbers select disjoint hunks in the reference.
FOCUS={
    "amaranth-lang__amaranth-814":(
        {"amaranth/hdl/ast.py":[730]}, {"amaranth/hdl/ast.py":[117,796]}),
    "amaranth-lang__amaranth-842":(
        {"amaranth/lib/data.py":[238]}, {"amaranth/lib/data.py":[662,697]}),
    "pvlib__pvlib-python-253":(
        {"pvlib/pvsystem.py":[512]}, {"pvlib/pvsystem.py":[489]}),
    "stfc__psyclone-2363":(
        {"src/psyclone/psyir/frontend/fparser2.py":[2437]},
        {"src/psyclone/psyir/frontend/fparser2.py":[4398,4412]}),
    "xknx__xknx-485":(
        {"xknx/io/knxip_interface.py":None,"xknx/io/udp_client.py":None,
         "xknx/knxip/cemi_frame.py":None,"xknx/knxip/tunnelling_request.py":None},
        {"xknx/telegram/address.py":None}),
    "automl__configspace-382":(
        {"src/ConfigSpace/hyperparameters/hp_components.py":[1,513]},
        {"src/ConfigSpace/hyperparameters/categorical.py":None}),
    "reata__sqllineage-235":(
        {"sqllineage/utils/sqlparse.py":None}, {"sqllineage/core/handlers/source.py":None}),
}
# No user-provided code is evaluated. These are fixed minimal task examples, isolated
# from canonical grading, with no added files in either the frozen or graded trees.
PUBLIC={
    "automl__configspace-382":"""
def test_issue():
    from ConfigSpace import ConfigurationSpace, Constant
    cs = ConfigurationSpace()
    cs.add(Constant("tags", ["a","b","c"]))
    assert str(cs.sample_configuration())
""",
    "reata__sqllineage-235":"""
from tests.helpers import assert_table_lineage_equal
def test_issue():
    assert_table_lineage_equal(
        "create table target_table as (select * from source_table_a join source_table_b using (some_id))",
        {"source_table_a","source_table_b"}, {"target_table"})
"""}


def check(row, raw, phase, spec):
    patch=subset(raw["patch"],spec) if spec else ""
    with tempfile.TemporaryDirectory(dir=sandbox.CACHE) as folder:
        repo=Path(folder)
        sandbox.unpack(raw,repo)
        if patch:
            sandbox.apply_patch(repo,patch)
        grade=sandbox.grade(raw,repo)
        result=dict(phase=phase,hunks=spec,patch_sha256=digest(patch),rc=grade["rc"],
                    missing=len(grade["missing"]),fixed=grade["fixed"],stable=grade["stable"],
                    error=contract_error(raw,grade),log_sha256=grade["log_sha256"],
                    result_sha256=digest(json.dumps(grade["results"],sort_keys=True)),
                    f2p={k:grade["results"][k] for k in raw["FAIL_TO_PASS"]})
        # This new diagnostic file only exists AFTER the official tests in this disposable copy.
        if row["task"] in PUBLIC:
            source=PUBLIC[row["task"]]
            path=repo/"test_issue_diagnostic.py"
            with path.open("x") as f:
                f.write(source)
            rc,log,_=sandbox.run_tests(repo,["--tb=short","-p","no:cacheprovider","-rA",path.name])
            from mile.upstream import grader
            results=grader.parse_log_pytest(log)
            result.update(example=dict(rc=rc,source_sha256=digest(source),log_sha256=digest(log),
                          result=results.get(path.name+"::test_issue"),
                          tail=[x[:200] for x in log.splitlines() if x.startswith(("E ","FAILED","ERROR"))][-4:]))
        return result


def main():
    if not __debug__:
        raise RuntimeError("use assertions")
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    rows={r["task"]:r for r in read(FINAL/"manifest.json") if r["decision"]=="selected"}
    report={}
    for t,(issue,extra) in FOCUS.items():
        row=rows[t]
        raw=read(ROOT/row["inputs"][0]["path"])
        assert sha256(sandbox.ARCHIVES/(t+".tar.gz"))==row["archive_sha256"]
        assert sha256(ROOT/row["inputs"][0]["path"])==row["inputs"][0]["sha256"]
        projected={name:None for name in read(ROOT/row["proof"])["editable"]}
        assert set(issue)|set(extra)<=set(projected)
        with enter(row):
            probes=[check(row,raw,phase,spec) for phase,spec in
                    [("base",{}),("issue",issue),("extra",extra),("all_editable",projected),
                     ("issue_repeat",issue),("extra_repeat",extra),("reset",{})]]
        def comparable(z):
            return (z["rc"],z["result_sha256"],z.get("example",{}).get("result"))
        stable=all(comparable(probes[i])==comparable(probes[j]) for i,j in ((0,6),(1,4),(2,5)))
        report[t]=dict(role=row["role"],commit=row["base_commit"],env=row["environment"],
                       f2p=row["f2p"],p2p=row["p2p"],stable=stable,probes=probes)
        print(t,stable,[(g["fixed"],g["stable"],g["rc"],g.get("example",{}).get("result"))
                        for g in probes],flush=True)
    write_once(args.out,dict(v2=sha256(FINAL/"lock.json"),script=sha256(Path(__file__)),tasks=report))


if __name__=="__main__":
    main()

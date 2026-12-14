"""Post-hoc checks on three Click issues. These never supply rewards or select models."""
from __future__ import annotations

from collections import Counter
import gzip
import json

from .agent import Agent, load_task
from .sandbox import ROOT, run_tests, apply_patch
from .prepare import save


CHECKS = {
    "pallets__click-2417": '''
import click

def test_custom_command_is_instantiated():
    class Custom(click.Command):
        pass
    class Commands(click.Group):
        command_class = Custom
    @click.group(cls=Commands)
    def root():
        pass
    @root.command
    def plain():
        pass
    @root.command()
    def parens():
        pass
    assert type(plain) is type(parens) is Custom
''',
    "pallets__click-1755": '''
import click

def test_plain_flag_and_custom_label():
    ctx = click.Context(click.Command("demo"))
    def description(setting):
        opt = click.Option(["--count"], default=None, show_default=setting)
        return opt.get_help_record(ctx)[1]
    assert "unlimited" in description("unlimited")
    assert "default:" not in description(True)
''',
    "pallets__click-2369": r'''
import click
from click.testing import CliRunner

def test_blank_and_visible_help():
    runner = CliRunner()
    def help_for(text):
        cmd = click.Command("demo", help=text)
        result = runner.invoke(cmd, ["--help"], terminal_width=70)
        assert result.exit_code == 0
        return result.output
    assert help_for("\n    \f\n\n    INTERNAL\n") == help_for("")
    assert "Visible" in help_for("Visible\f\nINTERNAL")
    assert "INTERNAL" not in help_for("Visible\f\nINTERNAL")
''',
}


def run_case(task, kind, t=None):
    a = Agent(load_task(task),train=False)
    try:
        if kind=="reference":
            apply_patch(a.repo,a.task["patch"])
        if t:
            for s in t["steps"]:
                if s["changed"]:
                    assert a.act(s["text"])["ok"]
            assert a.state == t["state"]
        testfile = a.repo/"test_mile_extra_check.py"
        assert not testfile.exists()
        testfile.write_text(CHECKS[task])
        rc,log,_ = run_tests(a.repo, ["-q","--tb=short","-p","no:cacheprovider",testfile.name])
        assert rc in (0,1), log[-600:]
        return dict(passed=rc==0, diagnostic=log[-600:] if rc else "")
    finally:
        a.close()


def main():
    records = {}
    for task in CHECKS:
        initial = run_case(task,"initial")
        reference = run_case(task,"reference")
        assert not initial["passed"] and reference["passed"], (task,initial,reference)
        records[task] = dict(initial=initial,reference=reference,attempts=[],unique_states={})
    locations = [("full01","base"),("full01","post"),("noback01","post"),
        ("guided01","base"),("guided01","full"),("guided01","post"),("full02","post"),("noback02","post")]
    for name,phase in locations:
        root = ROOT/"runs"/name
        path = root/(phase+".json")
        if not path.exists() or len(json.loads(path.read_text())) != len(json.loads((root/"split.json").read_text())["eval"]):
            continue
        for r in json.loads(path.read_text()):
            if r["task"] not in CHECKS or "passed" not in r:
                continue
            task = r["task"]
            stats = records[task]
            with gzip.open(root/(r["name"]+".json.gz"), "rt") as f:
                g = json.load(f)
            for j,t in enumerate(g["trajectories"],1):
                if t["solved"]:
                    if t["state"] not in stats["unique_states"]:
                        result = run_case(task,"sample",t)
                        stats["unique_states"][t["state"]] = dict(**result, patch=t["patch"])
                    stats["attempts"].append(dict(run=name,phase=phase,index=j,state=t["state"],
                        extra_passed=stats["unique_states"][t["state"]]["passed"]))
    for k,v in records.items():
        print(k, Counter((r["run"],r["phase"],r["extra_passed"]) for r in v["attempts"]))
    save(ROOT/"results"/"behavior.json",records)


if __name__=="__main__":
    main()

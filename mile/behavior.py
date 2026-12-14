"""Post-hoc checks on held-out fixes. These never supply rewards or select models."""
from __future__ import annotations

from collections import Counter
import gzip
import json
import csv

from .agent import Agent, load_task
from .sandbox import ROOT, run_tests, apply_patch
from .prepare import save


CHECKS = {
    "pallets__click-1481": '''
import click

def test_custom_command_names():
    class Tool(click.Command):
        pass
    cmd = Tool("print-summary")
    assert repr(cmd) == "<Tool print-summary>"
    cmd.name = "new-name"
    assert repr(cmd) == "<Tool new-name>"
    assert repr(click.Group("nested")) == "<Group nested>"
''',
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
    "astanin__python-tabulate-362": '''
from tabulate import tabulate

def test_false_string_not_converted_to_boolean():
    table = tabulate([["False"], [False], ["True"]], maxcolwidths=[3], tablefmt="plain")
    assert "".join(table.split()) == "FalseFalseTrue"
''',
    "keon__algorithms-402": '''
from itertools import product
from algorithms.stack.is_sorted import is_sorted

def test_all_short_stacks():
    for size in range(7):
        for values in product((-1,0,1), repeat=size):
            assert is_sorted(list(values)) == (list(values) == sorted(values)), values
''',
    "pylons__waitress-249": '''
import io
from waitress.buffers import ReadOnlyFileBasedBuffer

def test_no_seek_on_stream_and_offset_on_regular_file():
    class Stream(io.BytesIO):
        def seekable(self):
            return False
        def seek(self, *args):
            raise io.UnsupportedOperation("no seek")
        def tell(self):
            raise io.UnsupportedOperation("no position")
    ReadOnlyFileBasedBuffer(Stream(b"abc")).prepare()
    class Legacy:
        def __init__(self):
            self.buf = io.BytesIO(b"abcdef")
            self.seek = self.buf.seek
            self.tell = self.buf.tell
    fp = Legacy()
    fp.seek(2)
    assert ReadOnlyFileBasedBuffer(fp).prepare(3) == 3
    assert fp.tell() == 2
''',
    "pallets__click-1915": '''
import click
from click.testing import CliRunner

def test_same_command_registered_twice():
    root = click.Group("files")
    @click.command("underlying")
    @click.option("--dest")
    @click.pass_context
    def sub(ctx, dest):
        click.echo(ctx.info_name + " " + dest)
    defaults = {"first":{"dest":"one"}, "second":{"dest":"two"}}
    for alias in defaults:
        root.add_command(sub, name=alias)
    for alias, data in defaults.items():
        result = CliRunner().invoke(root, [alias], default_map=defaults)
        assert result.exit_code == 0
        assert result.output.strip() == alias + " " + data["dest"]
        assert sub.name == "underlying"
''',
    "pallets__click-2788": '''
import click
from click.testing import CliRunner

def test_flag_and_ordinary_option():
    @click.command()
    @click.option("--fast", flag_value="fast", envvar="TEST_SPEED")
    @click.option("--dest", envvar="TEST_DEST")
    def cmd(fast, dest):
        click.echo(f"{fast} {dest}")
    runner = CliRunner()
    assert runner.invoke(cmd, env={"TEST_SPEED":"anything","TEST_DEST":"here"}).output.strip() == "fast here"
    assert runner.invoke(cmd, ["--fast","--dest","manual"]).output.strip() == "fast manual"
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
        ("guided01","base"),("guided01","full"),("guided01","post"),("full02","post"),("noback02","post"),
        ("extra01","base"),("extra01","full"),("extra01","noback"),("extra02","full"),("extra02","noback"),
        ("guidedextra01","base"),("guidedextra01","full"),("guidedextra01","post")]
    locations += [(prefix+seed,"aligned") for prefix in ("matched","matchedextra") for seed in ("01","02")]
    table = []
    for name,phase in locations:
        root = ROOT/"runs"/name
        path = root/(phase+".json")
        if not path.exists() or len(json.loads(path.read_text())) != len(json.loads((root/"split.json").read_text())["eval"]):
            continue
        for r in json.loads(path.read_text()):
            if "passed" not in r or not any(r["passed"]):
                continue
            task = r["task"]
            stats = records.get(task)
            with gzip.open(root/(r["name"]+".json.gz"), "rt") as f:
                g = json.load(f)
            for j,t in enumerate(g["trajectories"],1):
                if t["solved"]:
                    row = dict(task=task,run=name,phase=phase,attempt=j,state=t["state"],
                               extra_passed="",policy=g["policy"])
                    table.append(row)
                    if stats is None:
                        continue
                    if t["state"] not in stats["unique_states"]:
                        result = run_case(task,"sample",t)
                        stats["unique_states"][t["state"]] = dict(**result, patch=t["patch"])
                    stats["attempts"].append(dict(run=name,phase=phase,index=j,state=t["state"],
                        extra_passed=stats["unique_states"][t["state"]]["passed"]))
                    row["extra_passed"] = int(stats["unique_states"][t["state"]]["passed"])
    for k,v in records.items():
        print(k, Counter((r["run"],r["phase"],r["extra_passed"]) for r in v["attempts"]))
    save(ROOT/"results"/"behavior.json",records)
    if table:
        with (ROOT/"results"/"behavior.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.DictWriter(f,fieldnames=list(table[0]))
            writer.writeheader()
            writer.writerows(table)


if __name__=="__main__":
    main()

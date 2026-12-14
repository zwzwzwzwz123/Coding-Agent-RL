"""Extra offline tests for the expanded study. Keys are frozen before model evaluation."""
from mile.behavior import CHECKS as PREVIOUS

CHECKS = {
    **PREVIOUS,
    "pallets__click-1615": '''
import click
from click.testing import CliRunner

def test_alias_and_canonical_context():
    class Alias(click.Group):
        def get_command(self, ctx, name):
            return super().get_command(ctx, "download" if name == "dl" else name)
    @click.group(cls=Alias)
    def cli():
        pass
    @cli.command()
    @click.pass_context
    def download(ctx):
        click.echo((ctx.info_name, ctx.parent.invoked_subcommand))
    for spelling in ["dl", "download"]:
        r = CliRunner().invoke(cli, [spelling])
        assert r.exit_code == 0
        assert r.output.strip() == "('download', 'download')"
''',
    "pallets__click-1930": '''
import click
from click.shell_completion import BashComplete

def test_absolute_and_relative_candidates():
    @click.command()
    @click.argument("item", type=click.Choice(["/one", "/only", "other"]))
    def cli(item):
        pass
    complete = BashComplete(cli, {}, "cli", "_CLI_COMPLETE")
    assert [c.value for c in complete.get_completions([], "/on")] == ["/one", "/only"]
    assert [c.value for c in complete.get_completions([], "ot")] == ["other"]
    assert "--help" in [c.value for c in complete.get_completions([], "--he")]
''',
    "pallets__click-2217": '''
import click

def test_group_callback_receives_the_actual_result():
    @click.group(invoke_without_command=True)
    def root():
        return {"kind": "default"}
    @root.command()
    def child():
        return {"kind": "sub"}
    @root.result_callback()
    def finish(value):
        return value["kind"]
    assert root.main([], standalone_mode=False) == "default"
    assert root.main(["child"], standalone_mode=False) == "sub"
''',
    "pallets__jinja-1449": '''
from jinja2 import Environment, StrictUndefined

def test_local_names_do_not_leak_across_capture():
    env = Environment(undefined=StrictUndefined)
    t = env.from_string("{% set report %}{% for row in rows %}[{{ row }}]{% endfor %}{% endset %}{{ report }}")
    assert t.render(rows=[7, 3]) == "[7][3]"
    assert t.render(rows=[]) == ""
''',
    "pallets__jinja-1702": '''
import asyncio
from jinja2.nativetypes import NativeEnvironment

def test_block_keeps_native_concat_in_both_modes():
    for async_mode in [False, True]:
        env = NativeEnvironment(enable_async=async_mode)
        t = env.from_string("{% block value %}{{ x }}{% endblock %}{{ self.value() }}")
        out = asyncio.run(t.render_async(x=42)) if async_mode else t.render(x=42)
        assert out == 4242
''',
    "pallets__jinja-1782": '''
import asyncio
from jinja2 import Environment

def test_unique_preserves_first_spelling_and_order():
    source = "{{ rows|map(attribute='name')|unique|join('/') }}"
    rows = [{"name": x} for x in ("Blue","Green","BLUE","red","green")]
    assert Environment().from_string(source).render(rows=rows) == "Blue/Green/red"
    t = Environment(enable_async=True).from_string(source)
    assert asyncio.run(t.render_async(rows=rows)) == "Blue/Green/red"
''',
    "jsonpickle__jsonpickle-469": '''
import datetime as dt
from zoneinfo import ZoneInfo
import jsonpickle

def test_aware_dates_preserve_zone_and_instant():
    for zone in ["UTC", "Asia/Tokyo"]:
        stamp = dt.datetime(2023, 6, 17, 4, 22, 5, 7, tzinfo=ZoneInfo(zone))
        restored = jsonpickle.decode(jsonpickle.encode({"stamp": stamp}))["stamp"]
        assert restored.timestamp() == stamp.timestamp()
        assert restored.tzinfo.key == zone
''',
    "codezonediitj__pydatastructs-211": '''
from pydatastructs import DynamicOneDimensionalArray

def test_reverse_only_filled_elements_after_growth():
    a = DynamicOneDimensionalArray(int, 0)
    for value in (1, 0, 8, 4):
        a.append(value)
    assert list(reversed(a)) == [4, 8, 0, 1]
    assert [a[i] for i in range(3)] == [1, 0, 8]
''',
    "pallets__jinja-1665": '''
from jinja2 import Environment, StrictUndefined

def test_branch_assignment_preserves_outer_value():
    template = Environment(undefined=StrictUndefined).from_string(
        "{% if a %}{% if b %}{% set value = 'A' %}{% endif %}"
        "{% elif c %}{% set value = 'C' %}{% else %}{% set value = 'D' %}{% endif %}{{ value }}")
    for a, b, c, expected in [(1,0,0,"orig"), (0,0,1,"C"), (1,1,1,"A"), (0,0,0,"D")]:
        assert template.render(a=a, b=b, c=c, value="orig") == expected
''',
    "pallets__click-1617": '''
import click

def test_dual_flags_report_the_selected_name():
    ctx = click.Context(click.Command("run"))
    for flag, label in [(True, "colour"), (False, "plain")]:
        opt = click.Option(["--colour/--plain"], default=flag, show_default=True)
        desc = opt.get_help_record(ctx)[1]
        assert "default: " + label in desc
''',
    "pallets__click-2696": '''
import click
from click.testing import CliRunner

def test_error_envvar_appears_only_when_requested():
    for visible in [True, False]:
        @click.command()
        @click.option("--level", envvar="APP_LEVEL", show_envvar=visible, required=True)
        def cli(level):
            pass
        res = CliRunner().invoke(cli, [])
        assert res.exit_code == 2
        assert "--level" in res.output
        assert ("APP_LEVEL" in res.output) == visible
''',
    "textualize__rich-3067": '''
from rich.highlighter import ReprHighlighter

def test_tilde_anywhere_in_web_address():
    for u in ["https://example.org/~a/b~d", "http://x.test/a?q=~value"]:
        styled = ReprHighlighter()("open " + u + " now")
        hits = [styled.plain[s.start:s.end] for s in styled.spans if s.style == "repr.url"]
        assert hits == [u]
''',
    "theacodes__nox-363": '''
from types import SimpleNamespace
from unittest.mock import Mock
from nox.sessions import Session, VirtualEnv

def test_install_uses_active_python_and_preserves_flags():
    runner = SimpleNamespace(venv=Mock(spec=VirtualEnv))
    session = SimpleNamespace(_runner=runner, _run=Mock())
    Session.install(session, "-e", ".", silent=False)
    session._run.assert_called_once_with("python", "-m", "pip", "install", "-e", ".",
                                        external="error", silent=False)
''',
    "stac-utils__pystac-1003": '''
from pystac.extensions.item_assets import AssetDefinition

def test_nested_extension_and_regular_fields():
    props = {"demo:scale": [2, 4], "demo:meta": {"k": 42}}
    asset = AssetDefinition.create("image", None, "image/jpeg", ["data"], extra_fields=props)
    data = asset.to_dict()
    assert data["title"] == "image" and data["roles"] == ["data"]
    assert all(data[k] == v for k,v in props.items())
    assert "demo:meta" not in AssetDefinition.create("other", None, None, None).to_dict()
''',
    "textualize__rich-2031": '''
from typing import NamedTuple
from rich.pretty import pretty_repr

def test_named_tuple_fields_nested_in_collections():
    class Part(NamedTuple):
        code: str
        quantity: int = 0
    value = pretty_repr([Part("blue"), (1, 2)])
    assert "Part(" in value and "code='blue'" in value and "quantity=0" in value
    assert "(1, 2)" in value
    lines = pretty_repr(Part("green"), max_width=16).splitlines()
    assert len(lines) >= 3
    assert any(line.strip().startswith("quantity=") for line in lines)
''',
    "pytest-dev__pluggy-251": '''
import pluggy

def test_two_methods_bound_to_one_hook():
    spec = pluggy.HookspecMarker("example")
    impl = pluggy.HookimplMarker("example")
    class Interface:
        @spec
        def render(self, label):
            pass
    class Plugin:
        @impl(specname="render")
        def wide(self, label):
            return label * 2
        @impl
        def render(self, label):
            return label
    pm = pluggy.PluginManager("example")
    pm.add_hookspecs(Interface)
    registered = Plugin()
    pm.register(registered)
    pm.check_pending()
    assert sorted(pm.hook.render(label="a")) == ["a", "aa"]
    pm.unregister(registered)
    assert pm.hook.render(label="b") == []
''',
    "joke2k__faker-2203": '''
from faker import Faker

def test_unique_profiles_are_still_dictionaries():
    fake = Faker("en_US")
    fake.seed_instance(6389)
    profiles = [fake.unique.profile(fields=("name","mail")) for _ in range(5)]
    assert all(isinstance(x, dict) and set(x) == {"name","mail"} for x in profiles)
    assert len({tuple(sorted(x.items())) for x in profiles}) == 5
''',
    "matthewwithanm__python-markdownify-230": '''
from markdownify import markdownify

def test_longest_backtick_run_and_plain_text():
    tick = chr(96)
    for n in (1, 2, 4):
        word = "a"+tick+"b"+tick*n+"c"
        border = tick*(n+1)
        result = markdownify("<code>"+word+"</code>").strip()
        assert result == border+" "+word+" "+border
    assert markdownify("<code>ok</code>").strip() == tick+"ok"+tick
''',
    "stac-utils__pystac-1018": '''
import pystac
from pystac import errors

def test_exception_reexport_and_catch():
    assert pystac.TemplateError is errors.TemplateError
    try:
        raise pystac.TemplateError("sample")
    except errors.TemplateError as exc:
        assert "sample" in str(exc)
''',
    "pyfilesystem__pyfilesystem2-473": '''
from fs._ftp_parse import parse_line

def test_unix_directories_with_permission_suffixes():
    for flags in ("drwxr-xr-x", "drwxr-xr-x.", "drwxr-xr-x+"):
        row = parse_line(flags + " 2 101 102 4096 Sep 23 2020 public files")
        assert row["basic"]["is_dir"] and row["basic"]["name"] == "public files"
''',
    "pyfilesystem__pyfilesystem2-396": '''
from fs._ftp_parse import parse_line

def test_ftp_file_names_with_time_markers():
    for name in ("AM sample.PM data", "TEST-11AM notes", "PM 12"):
        row = parse_line("11-02-18  03:33PM                 1337 " + name)
        assert row["basic"]["name"] == name
        assert row["details"]["size"] == 1337
        assert "modified" in row["details"]
''',
    "brazilian-utils__brutils-python-89": '''
from brutils.cpf import format_cpf

def test_invalid_cpf_is_not_just_formatted():
    for bad in ("11144477731", "11144477736", "11144477745"):
        assert format_cpf(bad) is None
    assert format_cpf("11144477735") == "111.444.777-35"
''',
    "crossgl__crosstl-95": '''
from crosstl.src.translator.lexer import Lexer
from crosstl.src.translator.parser import Parser

def test_shift_assignment_between_regular_statements():
    code = "shader Demo { vertex { void main() { int a = 32; a >>= 3; a += 2; } } }"
    result = Parser(Lexer(code).tokens).parse()
    assert result is not None
''',
    "digitalocean__pynetbox-138": '''
from unittest.mock import Mock
from pynetbox.core.response import Record

def test_set_fields_only_are_deduplicated():
    row = Record({"id": 1, "tagged_vlans": [2, 3], "other": [7,7]}, Mock(), Mock())
    row.tagged_vlans.extend([3, 2, 6])
    data = row.serialize()
    assert sorted(data["tagged_vlans"]) == [2, 3, 6]
    assert data["other"] == [7, 7]
''',
    "glotzerlab__signac-185": '''
import numpy as np
from signac.core.synceddict import _SyncedDict

def test_array_and_scalar_conversion():
    data = _SyncedDict()
    data["values"] = np.array([0, 4, 5], dtype=np.int64)
    data["count"] = np.int64(3)
    assert type(data["count"]) is int
    assert not isinstance(data["values"], np.ndarray)
    assert list(data["values"]) == [0, 4, 5]
''',
    "pymodbus-dev__pymodbus-1533": '''
from pymodbus.diag_message import DiagnosticStatusResponse

def test_tuple_and_list_have_identical_serialization():
    message = DiagnosticStatusResponse()
    message.sub_function_code = 0
    message.message = [4, 0, 27]
    expected = message.encode()
    message.message = tuple(message.message)
    assert len(expected) == 8 and message.encode() == expected
''',
    "python-semver__python-semver-261": '''
from semver import VersionInfo

def test_zero_components_survive_slicing():
    v = VersionInfo.parse("0.4.0-alpha")
    assert v[0] == v[2] == 0
    assert v[0:3] == (0, 4, 0)
    assert v[1:4] == (4, 0, "alpha")
''',
}

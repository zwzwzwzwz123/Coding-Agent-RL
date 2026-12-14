"""The only import shim. Keep the pinned upstream completely untouched."""
import sys
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "SWE-MILE"))
if sys.version_info < (3, 11):
    import tomli
    sys.modules.setdefault("tomllib", tomli)

from rllm.data import swerebench_v2_builder as builder
from rllm.data.swerebench_v2_filternorm import filter_filternorm_rows

REVISION = "346d85233c698227d320e3d14e9fe9df65e223ee"

# The Python parser is embedded in the official materializer as a literal script.
# Import it as a module so that neither its main() nor any task code runs here.
import types
grader = types.ModuleType("swe_mile_pinned_grader")
exec(compile(builder._GRADER_SCRIPT, "<upstream _GRADER_SCRIPT>", "exec"), grader.__dict__)


def metadata(task):
    return builder._milestone_metadata(builder._validate_row(task))


def load_algorithm(module, filename):
    # The normal trainer package eagerly imports distributed VERL/Ray.
    spec = importlib.util.spec_from_file_location(module, ROOT / "SWE-MILE/rllm/trainer" / filename)
    obj = importlib.util.module_from_spec(spec)
    sys.modules[module] = obj
    spec.loader.exec_module(obj)
    return obj


rloo = load_algorithm("mile_pinned_rl", "algorithms/rl_algo.py").calculate_rloo_advantages_per_group
partition = load_algorithm("mile_pinned_sampling", "dynamic_sampling.py").partition_uniform_outcome_groups

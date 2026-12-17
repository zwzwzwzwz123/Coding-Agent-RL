"""Run the local suite with the sole legacy log writer pointed at a private directory."""
from pathlib import Path
import os
import tempfile

os.environ.update(CUDA_VISIBLE_DEVICES="",PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
import pytest


class PrivateOutput:
    def __init__(self, work):
        self.work=work

    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_call(self, item):
        if item.nodeid.endswith("test_credit.py::test_increment_and_regression"):
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(item.module,"ROOT",self.work)
                yield
        else:
            yield


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as d:
        (Path(d)/"logs").mkdir()
        code=pytest.main(["tests","-q","-p","no:cacheprovider"],plugins=[PrivateOutput(Path(d))])
        if code==0 and not (Path(d)/"logs"/"credit-proof.json").exists():
            raise RuntimeError("credit integration test did not run")
        raise SystemExit(code)

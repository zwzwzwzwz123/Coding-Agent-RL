import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from dev_scale import ranking
from effective_delta import compare_factors, product
from training_diagnostics import extra_brace


def test_effective_weights_matched_to_dense_product():
    rng = np.random.default_rng(42)
    a,b,c,d = [rng.normal(size=shape) for shape in [(3,9),(11,3),(3,9),(11,3)]]
    dense_one, dense_two = b @ a, d @ c
    assert product((a,b),(c,d)) == pytest.approx(np.vdot(dense_one,dense_two))
    values = compare_factors({"x":(a,b)},{"x":(c,d)})
    assert values["distance"] == pytest.approx(np.linalg.norm(dense_one-dense_two))
    assert values["relative_to_full"] == pytest.approx(np.linalg.norm(dense_one-dense_two)/np.linalg.norm(dense_one))
    assert compare_factors({"x":(a,b)},{"x":(a*2,b/2)})["cosine"] == pytest.approx(1.)


def test_dev_tiebreak():
    base = dict(solved_attempts=3,solved_any=2,edited_complete_verdict=8,generated=600)
    assert ranking(dict(base,solved_attempts=4,solved_any=1)) > ranking(base)
    assert ranking(dict(base,solved_any=3,edited_complete_verdict=3)) > ranking(base)
    assert ranking(dict(base,edited_complete_verdict=9,generated=800)) > ranking(base)
    assert ranking(dict(base,generated=400)) > ranking(base)


def test_trailing_brace_count_only():
    assert extra_brace('{"tool":"search","query":"a"}}') == "search"
    assert extra_brace('{"tool":"search","query":"a"}') == ""
    assert extra_brace('{"tool":"search","query":"a"}} more') == ""

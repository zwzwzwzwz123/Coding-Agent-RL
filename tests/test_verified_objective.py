"""Use the exact frozen loss expression with CPU tensors. No actor or optimizer."""
import ast
from pathlib import Path

import pytest

torch = pytest.importorskip("torch")


def objective():
    source = Path(__file__).resolve().parents[1]/"mile/worker.py"
    tree = ast.parse(source.read_text(encoding="utf8"))
    loss, = [f for f in tree.body if isinstance(f,ast.FunctionDef) and f.name=="clipped_objective"]
    ns = {"torch":torch}
    exec(compile(ast.Module(body=[loss],type_ignores=[]),str(source),"exec"),ns)
    return ns["clipped_objective"]


@pytest.mark.parametrize("m",[5,6])
def test_mixed_group_token_denominator_and_derivative(m):
    loss = objective()
    scores = [1.0]+[0.]*(m-1)
    weights = [s-(sum(scores)-s)/(m-1)+.02 for s in scores]
    sizes = [3,12,1,4,7,2][:m]
    mass = sum(sizes)
    x = torch.tensor(0.,dtype=torch.float64,device="cpu",requires_grad=True)
    means = []
    for size,a in zip(sizes,weights):
        current = x.expand(size)
        old = torch.zeros_like(current)
        terms,kl,ratio = loss(current,old,old,a,.001)
        assert torch.all(kl==0) and torch.all(ratio==1)
        (terms.sum()/mass).backward()
        means.append(terms.sum().item()/mass)
    expected = -sum(n*w for n,w in zip(sizes,weights))/mass
    assert sum(means)==pytest.approx(expected,abs=1e-12)
    assert x.grad.item()==pytest.approx(expected,abs=1e-12)
    assert abs(x.grad.item()+sum(weights)/m)>1e-3


def test_clipping_and_reference_penalty():
    loss=objective()
    x=torch.tensor([.5,-.5,.5,-.5],dtype=torch.float64,device="cpu",requires_grad=True)
    old=torch.zeros_like(x)
    w=torch.tensor([1.,-1.,-1.,1.],dtype=x.dtype,device="cpu")
    terms,kl,ratio=loss(x,old,old,w,0.)
    assert torch.all(kl>=0)
    assert terms[0].item()==pytest.approx(-1.28)
    assert terms[1].item()==pytest.approx(.8)
    terms.sum().backward()
    assert torch.all(x.grad[:2]==0)
    assert x.grad[2].item()==pytest.approx(ratio[2].item())
    assert x.grad[3].item()==pytest.approx(-ratio[3].item())

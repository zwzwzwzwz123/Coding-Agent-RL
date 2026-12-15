"""A CPU-only toy graph checks that the four gradient buffers remain independent."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))


def test_gradient_buffers_match_independent_autograd():
    torch = pytest.importorskip("torch", reason="Run on the separate PyTorch host")
    from gradient_probe import measure

    class Toy:
        step = 0

        def __init__(self):
            self.params = [torch.nn.Parameter(torch.tensor(v, dtype=torch.float32)) for v in (.2,-.3)]

        def logp(self,s):
            x = torch.tensor(s["output_ids"],dtype=torch.float32)
            return torch.nn.functional.logsigmoid(self.params[0]*x+self.params[1])

    def objective(now,old,ref,weight,kl):
        ratio=(now-old).exp()
        d = ref-now
        k3 = d.exp() - d - 1
        return -ratio*weight + kl*k3, k3, ratio

    actor = Toy()
    items = [dict(output_ids=[1,2],full=.4,noback=.3,near_only=.35),
             dict(output_ids=[-2],full=-.1,noback=-.2,near_only=-.2)]
    result = measure(actor,items,objective,.001)
    assert result["duplicate"]["distance"] == 0
    assert all(p.grad is None for p in actor.params)
    expected = {}
    for key in ("full","near_only","noback"):
        # An independent first-step derivative at ratio 1 has coefficient -advantage/tokens.
        loss = -sum(actor.logp(s).sum()*s[key] for s in items)/3
        expected[key] = torch.stack(torch.autograd.grad(loss,actor.params))
        assert result[key]["norm"] == pytest.approx(expected[key].norm().item(),rel=2e-6)
        if key != "full":
            assert result[key]["distance"] == pytest.approx((expected[key]-expected["full"]).norm().item(), abs=1e-7)

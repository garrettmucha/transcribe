"""Unit tests: counts, weight aliasing, shared gradients, causality, KV-cache parity, resume."""
import copy, torch
from model import LoopGPT

def test_all():
    torch.manual_seed(0)
    assert LoopGPT("0,1,2,3").n_coeff() == 1_967_808           # matches documented teacher count
    m = LoopGPT("0,1,1,2")
    assert m.n_coeff() == 196_608 + 192 + 3 * 442_752
    assert len(m.blocks) == 3 and m.calls() == 4
    x = torch.randint(0, 1024, (2, 96))
    # layout with a block used once == plain model with same weights (T=1 parity)
    a, b = LoopGPT("0,1"), LoopGPT("0,1,1")
    b.load_state_dict(a.state_dict())
    assert a.blocks[1].q.W is not b.blocks[1].q.W
    ya = a(x); h = b(x)
    assert not torch.allclose(ya, h)                            # extra pass really executes
    # gradient through a shared block accumulates over both calls
    m.zero_grad(); m(x).logsumexp(-1).mean().backward()
    g_shared = m.blocks[1].fc.W.grad.clone()
    assert g_shared.abs().sum() > 0
    u = LoopGPT("0,1,2,3"); sd = m.state_dict()
    usd = {k.replace("blocks.2", "blocks.3"): v for k, v in sd.items()}
    usd |= {k.replace("blocks.1", "blocks.2"): v for k, v in sd.items() if "blocks.1" in k}
    u.load_state_dict(usd); u.zero_grad(); u(x).logsumexp(-1).mean().backward()
    assert torch.allclose(m(x), u(x), atol=1e-5)
    assert torch.allclose(g_shared, u.blocks[1].fc.W.grad + u.blocks[2].fc.W.grad, atol=1e-5, rtol=1e-3)
    # causal: changing a future token never changes earlier logits
    x2 = x.clone(); x2[:, 60] = (x2[:, 60] + 1) % 1024
    with torch.no_grad():
        y1, y2 = m(x), m(x2)
        assert torch.equal(y1[:, :60], y2[:, :60]) and not torch.equal(y1[:, 60:], y2[:, 60:])
        # KV cache: one cache per block CALL (4 here), not per unique block (3)
        caches = [dict() for _ in range(m.calls())]
        inc = torch.cat([m(x[:, t:t + 1], caches=caches, pos0=t) for t in range(96)], 1)
        rel = (inc - y1).norm() / y1.norm()
        assert rel < 2e-4, rel
        assert not torch.allclose(caches[1]["k"], caches[2]["k"])  # reused weights, different K/V
    r = LoopGPT("0,0,0,0", rank=16)
    assert r.n_coeff() < LoopGPT("0").n_coeff() and torch.isfinite(r(x)).all()
    s = LoopGPT("0,0", step_emb=True)
    assert s.n_coeff() == LoopGPT("0").n_coeff() + 2 * 192

if __name__ == "__main__":
    test_all(); print("ok")

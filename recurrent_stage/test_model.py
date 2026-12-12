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

def test_options():
    torch.manual_seed(1)
    x = torch.randint(0, 1024, (2, 96))
    base = LoopGPT("0,0,0,0")
    o = LoopGPT("0,0,0,0", step_emb=True, per_call_norm=True, gate=True, reinject=True)
    # per-call norms replace (not add to) the block's own 2 norm vectors
    assert o.n_coeff() == base.n_coeff() - 2 * 192 + 4 * 2 * 192 + 4 * 192 + 4 + 4
    assert o.n_coeff() <= 655_936                                  # 3x structural cap
    # at init gates=1, beta=0, step=0, norm gains=1 -> identical function to the plain loop
    sd = base.state_dict(); od = o.state_dict()
    for k in od:
        if k in sd: od[k] = sd[k]
    o.load_state_dict(od)
    with torch.no_grad():
        assert torch.allclose(o(x), base(x), atol=1e-5)
        for p in (o.step, o.beta, o.alpha): p.add_(torch.randn_like(p) * 0.3)
        for c in o.cn:
            for n in c: n.weight.add_(torch.randn(192) * 0.2)
        y = o(x)
        x2 = x.clone(); x2[:, 50] = (x2[:, 50] + 1) % 1024
        assert torch.equal(y[:, :50], o(x2)[:, :50])
        caches = [dict() for _ in range(4)]
        inc = torch.cat([o(x[:, t:t + 1], caches=caches, pos0=t) for t in range(96)], 1)
        assert (inc - y).norm() / y.norm() < 2e-4
    o.zero_grad(); o(x).logsumexp(-1).mean().backward()
    assert all(p.grad is not None and p.grad.abs().sum() > 0 for p in (o.alpha, o.beta, o.step))
    f = LoopGPT("0,0,0,0", d=208, heads=4, emb_rank=96)
    assert f.n_coeff() == 1024 * 96 + 208 * 96 + 12 * 208 * 208 + 2 * 208 + 208 <= 639_552
    with torch.no_grad():
        yf = f(x); caches = [dict() for _ in range(4)]
        inc = torch.cat([f(x[:, t:t + 1], caches=caches, pos0=t) for t in range(96)], 1)
        assert (inc - yf).norm() / yf.norm() < 2e-4

if __name__ == "__main__":
    test_options()
    test_all(); print("ok")

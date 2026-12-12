"""NanoGPT-style causal LM with an explicit block *layout* so depth can reuse weights.

layout "0,1,1,2"  -> 3 unique blocks, 4 block calls; calls 2 and 3 are the SAME module object.
Matches the earlier project's teacher shape at width=192, layout "0,1,2,3":
no linear biases, weight-only LayerNorm, fixed sinusoidal positions, tied embedding/head
-> 1,967,808 unique coefficients.
"""
import math
import torch, torch.nn as nn, torch.nn.functional as F


class LN(nn.Module):
    def __init__(s, d):
        super().__init__(); s.weight = nn.Parameter(torch.ones(d))
    def forward(s, x):
        return F.layer_norm(x, x.shape[-1:], s.weight, None)


class Lin(nn.Module):
    """Bias-free linear; rank>0 stores W = U @ V (only U, V are counted/stored)."""
    def __init__(s, i, o, rank=0, std=0.02):
        super().__init__()
        s.rank = rank
        if rank:
            s.U = nn.Parameter(torch.randn(o, rank) * math.sqrt(std / math.sqrt(rank)))
            s.V = nn.Parameter(torch.randn(rank, i) * math.sqrt(std / math.sqrt(rank)))
        else:
            s.W = nn.Parameter(torch.randn(o, i) * std)
    def weight(s):
        return s.U @ s.V if s.rank else s.W
    def forward(s, x):
        return F.linear(F.linear(x, s.V), s.U) if s.rank else F.linear(x, s.W)


class Block(nn.Module):
    def __init__(s, d, heads, rank=0, depth_scale=4, own_norm=True):
        super().__init__()
        s.h = heads
        ps = 0.02 / math.sqrt(2 * depth_scale)
        if own_norm:
            s.n1, s.n2 = LN(d), LN(d)
        s.q, s.k, s.v = Lin(d, d, rank), Lin(d, d, rank), Lin(d, d, rank)
        s.o = Lin(d, d, rank, ps)
        s.fc = Lin(d, 4 * d, rank)
        s.pr = Lin(4 * d, d, rank, ps)
    def forward(s, x, cache=None, norms=None):
        B, T, D = x.shape
        n1, n2 = norms if norms is not None else (s.n1, s.n2)
        y = n1(x)
        sp = lambda t: t.view(B, T, s.h, D // s.h).transpose(1, 2)
        q, k, v = sp(s.q(y)), sp(s.k(y)), sp(s.v(y))
        if cache is None:
            a = F.scaled_dot_product_attention(q, k, v, is_causal=True)
        else:  # incremental decode: cache is a dict private to ONE block call (not one module)
            if "k" in cache:
                k = torch.cat([cache["k"], k], 2); v = torch.cat([cache["v"], v], 2)
            cache["k"], cache["v"] = k, v
            a = F.scaled_dot_product_attention(q, k, v)
        x = x + s.o(a.transpose(1, 2).reshape(B, T, D))
        return x + s.pr(F.gelu(s.fc(n2(x))))


def sinus(n, d):
    p = torch.arange(n)[:, None]
    i = torch.arange(0, d, 2)[None]
    a = p / (10000 ** (i / d))
    e = torch.zeros(n, d)
    e[:, 0::2] = torch.sin(a); e[:, 1::2] = torch.cos(a)[:, : d // 2]
    return e


class LoopGPT(nn.Module):
    def __init__(s, layout, d=192, heads=3, vocab=1024, ctx=96, rank=0, step_emb=False,
                 per_call_norm=False, gate=False, reinject=False, emb_rank=0):
        super().__init__()
        s.layout = [int(t) for t in layout.split(",")] if isinstance(layout, str) else list(layout)
        nb = max(s.layout) + 1
        assert sorted(set(s.layout)) == list(range(nb))
        nc = len(s.layout)
        if emb_rank:   # factorised tied embedding: token vector = emb @ eproj.T, logits = (h @ eproj) @ emb.T
            sd = math.sqrt(0.02 / math.sqrt(emb_rank))
            s.emb = nn.Parameter(torch.randn(vocab, emb_rank) * sd)
            s.eproj = nn.Parameter(torch.randn(d, emb_rank) * sd)
        else:
            s.emb = nn.Parameter(torch.randn(vocab, d) * 0.02); s.eproj = None
        s.blocks = nn.ModuleList([Block(d, heads, rank, nc, own_norm=not per_call_norm) for _ in range(nb)])
        # per-call (per-pass) LayerNorm gains: the reused block gets its own 2 norm vectors on every call
        s.cn = nn.ModuleList([nn.ModuleList([LN(d), LN(d)]) for _ in range(nc)]) if per_call_norm else None
        # per-call scalar residual gate: x <- x + alpha_c * (block(x) - x), init 1 (= plain loop)
        s.alpha = nn.Parameter(torch.ones(nc)) if gate else None
        # per-call input reinjection: x <- x + beta_c * h0 before call c, init 0 (= plain loop)
        s.beta = nn.Parameter(torch.zeros(nc)) if reinject else None
        s.nf = LN(d)
        s.register_buffer("pos", sinus(ctx, d), persistent=False)
        # optional per-call additive step embedding (counted): tells a reused block which pass it is on
        s.step = nn.Parameter(torch.zeros(len(s.layout), d)) if step_emb else None
        s.d = d
    def forward(s, idx, caches=None, pos0=0, trace=None):
        e = s.emb[idx] if s.eproj is None else F.linear(s.emb[idx], s.eproj)
        x = e * math.sqrt(s.d) + s.pos[pos0: pos0 + idx.shape[1]]
        h0 = x
        for c, b in enumerate(s.layout):
            if s.step is not None:
                x = x + s.step[c]
            if s.beta is not None and c > 0:
                x = x + s.beta[c] * h0
            x0 = x
            x = s.blocks[b](x, None if caches is None else caches[c], None if s.cn is None else s.cn[c])
            if s.alpha is not None:
                x = x0 + s.alpha[c] * (x - x0)
            if trace is not None:
                trace.append(((x - x0).norm(dim=-1) / x0.norm(dim=-1)).mean().item())
        x = s.nf(x)
        return F.linear(x, s.emb) if s.eproj is None else F.linear(x @ s.eproj, s.emb)
    def n_coeff(s):
        return sum(p.numel() for p in s.parameters())
    def calls(s):
        return len(s.layout)

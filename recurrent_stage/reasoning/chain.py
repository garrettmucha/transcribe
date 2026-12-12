"""Synthetic multi-step reasoning task: pointer chasing around a random cycle.

Each example draws 20 of 60 node ids and arranges them in one random cycle f (so f^k(s) != s for
k < 20: no "answer = start" shortcut, and the 40 absent ids make copying a table value informative).
Input : the 20 edges (key -> value) of f, one position per edge in shuffled order
        (embedding = key_emb[key] + node_emb[value], no position signal), then  Q s
direct: ... Q s s .. s    (K copies of s)   -> predict f^j(s) at copy j          (no written steps:
        the input never contains an intermediate node; j is visible through the copy's position;
        fixed number of block calls)
latent: ... Q s           -> predict f^j(s) at s after j + c block calls         (no extra tokens;
        the hop count is given only by how many times the model is run)
cot   : ... Q s x1 x2 ..  -> predict x_{j+1} = f(x_j) at every chain position    (written steps)
Difficulty = number of hops. Every training example is supervised at hops 1..--kmax (so all three
modes get kmax targets per example); test on hops 1..16.

Models reuse Block from ../model.py. `--blocks n` unique blocks are called cyclically.
`--passes fixed:T` = T block calls (direct, cot); `--passes adaptive:c` = j + c calls for hop j (latent).
"""
import argparse, hashlib, json, math, os, sys, time
from pathlib import Path
import numpy as np, torch, torch.nn as nn, torch.nn.functional as F
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from model import Block, LN, sinus

M, N, KTEST = 60, 20, 16            # alphabet, nodes per example (= cycle length), max test hops
Q, H, VOCAB, CTX = M, M + 1, M + 2, 40

def make(rng, B, kmin, kmax, k=None):
    cyc = np.argsort(rng.random((B, M)), 1)[:, :N]              # cycle order: f(cyc[i]) = cyc[i+1 mod N]
    sh = np.argsort(rng.random((B, N)), 1)                      # table slot order
    keys = np.take_along_axis(cyc, sh, 1); vals = np.take_along_axis(cyc, (sh + 1) % N, 1)
    k = rng.integers(kmin, kmax + 1, B) if k is None else np.full(B, k)
    K = int(k.max()); s0 = rng.integers(0, N, B)
    ch = np.take_along_axis(cyc, (s0[:, None] + np.arange(K + 1)[None]) % N, 1)
    return torch.from_numpy(keys), torch.from_numpy(vals), ch, k

class Net(nn.Module):
    def __init__(s, d, heads, blocks, depth_scale):
        super().__init__()
        s.emb = nn.Parameter(torch.randn(VOCAB, d) * 0.02)      # nodes + Q + H; tied output head
        s.kemb = nn.Parameter(torch.randn(M, d) * 0.02)         # key role embedding for table slots
        s.blocks = nn.ModuleList([Block(d, heads, 0, depth_scale) for _ in range(blocks)])
        s.nf = LN(d); s.d = d
        s.register_buffer("pos", sinus(CTX, d), persistent=False)
    def run(s, keys, vals, tail, T, off=0, ans=None):
        """T block calls. tail = tokens after the table (Q first); positions count from Q (+off).
        Returns final hidden states and, if ans (index into tail) is given, the hidden state at
        each example's answer position after every call (list of T tensors B x d)."""
        x = torch.cat([(s.kemb[keys] + s.emb[vals]) * math.sqrt(s.d),
                       s.emb[tail] * math.sqrt(s.d) + s.pos[off: off + tail.shape[1]]], 1)
        ar = torch.arange(x.shape[0]); outs = []
        for c in range(T):
            x = s.blocks[c % len(s.blocks)](x)
            if ans is not None:
                outs.append(x[ar, N + ans])
        return x[:, N:], outs
    def head(s, h):
        return F.linear(s.nf(h), s.emb)
    def n_coeff(s):
        return sum(p.numel() for p in s.parameters())

def hop_logits(m, keys, vals, ch, K, policy, fill):
    """Logits (B, K, V) for hops 1..K and their targets."""
    B = len(ch); kind, v = policy.split(":"); v = int(v)
    y = torch.from_numpy(ch[:, 1:K + 1])
    if fill:      # direct: K copies of the start node, fixed number of calls, read every copy
        assert kind == "fixed"
        tail = torch.from_numpy(np.concatenate([np.full((B, 1), Q), np.repeat(ch[:, :1], K, 1)], 1))
        h, _ = m.run(keys, vals, tail, v)
        return m.head(h[:, 1:]), y
    assert kind == "adaptive"   # latent: no fillers, read the start-node position after j + c calls
    tail = torch.from_numpy(np.concatenate([np.full((B, 1), Q), ch[:, :1]], 1))
    _, outs = m.run(keys, vals, tail, K + v, 0, torch.ones(B, dtype=torch.long))
    return m.head(torch.stack(outs[v:], 1)), y

@torch.no_grad()
def eval_direct(m, policy, n, fill=True, seed=10_000):
    keys, vals, ch, _ = make(np.random.default_rng([seed, 99]), n, 0, 0, KTEST)
    lg, y = hop_logits(m, keys, vals, ch, KTEST, policy, fill)
    a = (lg.argmax(-1) == y).float().mean(0)
    return {k: float(a[k - 1]) for k in range(1, KTEST + 1)}

@torch.no_grad()
def eval_cot(m, T, n, seed=10_000):
    """Greedy free-running generation of 16 steps; accuracy of the k-th written node."""
    acc = {}
    keys, vals, ch, _ = make(np.random.default_rng([seed, 99]), n, 0, 0, KTEST)
    tail = torch.from_numpy(np.concatenate([np.full((n, 1), Q), ch[:, :1]], 1))
    for k in range(1, KTEST + 1):
        h, _ = m.run(keys, vals, tail, T)
        nxt = m.head(h[:, -1]).argmax(-1)
        acc[k] = float((nxt == torch.from_numpy(ch[:, k])).float().mean())
        tail = torch.cat([tail, nxt[:, None]], 1)
    return acc

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True); ap.add_argument("--out", default="results")
    ap.add_argument("--mode", choices=["direct", "latent", "cot"], required=True)
    ap.add_argument("--width", type=int, default=64); ap.add_argument("--heads", type=int, default=2)
    ap.add_argument("--blocks", type=int, required=True); ap.add_argument("--passes", required=True)
    ap.add_argument("--extra-eval", default="", help="comma list of extra pass policies scored at the end")
    ap.add_argument("--kmax", type=int, default=8); ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--steps", type=int, required=True); ap.add_argument("--batch", type=int, default=128)
    ap.add_argument("--lr", type=float, default=1e-3); ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--eval-every", type=int, default=500); ap.add_argument("--threads", type=int, default=1)
    a = ap.parse_args()
    torch.set_num_threads(a.threads); torch.manual_seed(a.seed)
    rd = Path(a.out) / a.run_id; rd.mkdir(parents=True, exist_ok=True)
    if (rd / "metrics.json").exists():
        return
    kind, v = a.passes.split(":")
    typical = int(v) if kind == "fixed" else a.kmax + int(v)
    m = Net(a.width, a.heads, a.blocks, typical)
    cfg = dict(vars(a), n_coeff=m.n_coeff(), task=dict(alphabet=M, nodes=N, vocab=VOCAB, ctx=CTX, ktest=KTEST))
    (rd / "config.json").write_text(json.dumps(cfg, indent=1))
    dec = [p for p in m.parameters() if p.ndim > 1]; nod = [p for p in m.parameters() if p.ndim <= 1]
    opt = torch.optim.AdamW([{"params": dec, "weight_decay": 0.01}, {"params": nod, "weight_decay": 0.0}],
                            lr=a.lr, betas=(0.9, 0.95))
    step0 = 0; ck = rd / "checkpoint_latest.pt"
    if ck.exists():
        z = torch.load(ck); m.load_state_dict(z["model"]); opt.load_state_dict(z["opt"]); step0 = z["step"]
    def lr_at(t):
        if t < a.warmup: return a.lr * (t + 1) / a.warmup
        return a.lr * (0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * (t - a.warmup) / max(1, a.steps - a.warmup))))
    fill = a.mode == "direct"
    def quick():
        m.eval()
        r = eval_cot(m, int(v), 500) if a.mode == "cot" else eval_direct(m, a.passes, 500, fill)
        m.train(); return r
    t0 = time.time(); c0 = time.process_time(); ema = None; log = open(rd / "train.jsonl", "a")
    for step in range(step0, a.steps):
        rng = np.random.default_rng([a.seed, step])
        keys, vals, ch, k = make(rng, a.batch, a.kmax, a.kmax)
        for g in opt.param_groups: g["lr"] = lr_at(step)
        if a.mode != "cot":
            lg, y = hop_logits(m, keys, vals, ch, a.kmax, a.passes, fill)
            loss = F.cross_entropy(lg.reshape(-1, VOCAB), y.reshape(-1))
        else:   # written steps; random position offset so chain positions beyond kmax are not unseen
            K = int(k.max()); tail = torch.from_numpy(np.concatenate([np.full((a.batch, 1), Q), ch[:, :K]], 1))
            mask = torch.from_numpy(np.arange(K)[None] < k[:, None])
            h, _ = m.run(keys, vals, tail, int(v), int(rng.integers(0, KTEST + 1)))
            loss = F.cross_entropy(m.head(h[:, 1:])[mask], torch.from_numpy(ch[:, 1:K + 1])[mask])
        opt.zero_grad(set_to_none=True); loss.backward()
        torch.nn.utils.clip_grad_norm_(m.parameters(), 1.0); opt.step()
        ema = loss.item() if ema is None else 0.98 * ema + 0.02 * loss.item()
        if (step + 1) % a.eval_every == 0 or step + 1 == a.steps:
            q = quick()
            rec = dict(step=step + 1, loss_ema=ema, wall_s=time.time() - t0, acc={str(k): q[k] for k in (1, 2, 4, 6, 8, 10, 12, 16)})
            log.write(json.dumps(rec) + "\n"); log.flush(); print(json.dumps(rec), flush=True)
            torch.save(dict(model=m.state_dict(), opt=opt.state_dict(), step=step + 1), str(ck) + ".tmp")
            os.replace(str(ck) + ".tmp", ck)
    m.eval()
    res = {}
    if a.mode == "cot":
        res["cot:" + a.passes] = eval_cot(m, int(v), 2000)
    else:
        for pol in [a.passes] + [p for p in a.extra_eval.split(",") if p]:
            res[pol] = eval_direct(m, pol, 2000, fill)
    sd = {k_: t.detach().numpy().astype(np.float16) for k_, t in m.state_dict().items()}
    np.savez(rd / "final_fp16.npz", **sd)
    sha = hashlib.sha256((rd / "final_fp16.npz").read_bytes()).hexdigest()
    (rd / "metrics.json").write_text(json.dumps(dict(run_id=a.run_id, n_coeff=m.n_coeff(), steps=a.steps,
        acc=res, loss_ema=ema, cpu_s=time.process_time() - c0, wall_s=time.time() - t0, weights_sha256=sha,
        note="accuracy evaluated on FP32 weights; npz is the FP16 copy"), indent=1))
    ck.unlink(missing_ok=True)

if __name__ == "__main__":
    main()

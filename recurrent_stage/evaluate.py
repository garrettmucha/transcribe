"""Score frozen final_fp16.npz checkpoints on a split; paired article-bootstrap vs same-seed D4.

Writes results/eval_<split>.json plus per-window losses. For split=test it refuses to run twice
(lock file) so the test set cannot be used for selection.
"""
import argparse, hashlib, json, sys
from pathlib import Path
import numpy as np, torch
from model import LoopGPT
from train import nll_per_window

def load(rd):
    c = json.loads((rd / "config.json").read_text())
    m = LoopGPT(c["layout"], c["width"], c["heads"], rank=c["rank"], step_emb=c["step_emb"],
                per_call_norm=c.get("per_call_norm", False), gate=c.get("gate", False),
                reinject=c.get("reinject", False), emb_rank=c.get("emb_rank", 0))
    raw = (rd / "final_fp16.npz").read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    assert sha == json.loads((rd / "metrics.json").read_text())["weights_sha256"]
    z = np.load(rd / "final_fp16.npz")
    m.load_state_dict({k: torch.from_numpy(z[k].astype(np.float32)) for k in z.files}, strict=True)
    return m.eval(), c, sha

def boot_upper(d, art, n=2000, seed=12345):
    ids = np.unique(art)
    s = np.array([d[art == i].sum() for i in ids]); k = np.array([(art == i).sum() for i in ids])
    g = np.random.default_rng(seed); r = g.integers(0, len(ids), (n, len(ids)))
    return float(np.quantile(s[r].sum(1) / k[r].sum(1), 0.95))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--data", required=True)
    ap.add_argument("--results", default="results")
    ap.add_argument("--prefix", default="main_")
    ap.add_argument("--max-windows", type=int, default=0)
    ap.add_argument("--ref", default="", help="reference run-id template, e.g. xl_D4_s{seed}; default <prefix>D4_s<seed>")
    a = ap.parse_args()
    torch.set_num_threads(4)
    res = Path(a.results); tag = a.prefix + a.split; outp = res / f"eval_{tag}.json"
    if a.split == "test" and outp.exists():
        sys.exit("test split already scored; refusing to re-run (locked)")
    W = np.load(Path(a.data) / f"{a.split}_windows.npy"); A = np.load(Path(a.data) / f"{a.split}_articles.npy")
    if a.max_windows: W, A = W[: a.max_windows], A[: a.max_windows]
    runs = sorted(p.parent for p in res.glob(a.prefix + "*/metrics.json"))
    losses, rows = {}, []
    for rd in runs:
        m, c, sha = load(rd)
        losses[rd.name] = nll_per_window(m, W)
        rows.append({"run_id": rd.name, "arm": rd.name.split("_")[1], "seed": c["seed"], "layout": c["layout"],
                     "width": c["width"], "rank": c["rank"], "n_coeff": c["n_coeff"], "block_calls": c["block_calls"],
                     "steps": c["steps"], "weights_sha256": sha, "nll": float(losses[rd.name].mean()),
                     "ppl": float(np.exp(losses[rd.name].mean()))})
        print(rows[-1]["run_id"], rows[-1]["nll"], flush=True)
    for r in rows:
        ref = a.ref.format(seed=r["seed"]) if a.ref else f"{a.prefix}D4_s{r['seed']}"
        if ref not in losses and (res / ref / "metrics.json").exists():
            losses[ref] = nll_per_window(load(res / ref)[0], W)
        if ref in losses:
            d = losses[r["run_id"]] - losses[ref]
            r["dnll_vs_D4"] = float(d.mean()); r["dppl_pct"] = float(100 * np.expm1(d.mean()))
            r["dppl_pct_upper95"] = float(100 * np.expm1(boot_upper(d, A))) if r["run_id"] != ref else 0.0
    np.savez_compressed(res / f"eval_{tag}_window_nll.npz", **{k: v.astype(np.float32) for k, v in losses.items()})
    outp.write_text(json.dumps({"split": a.split, "windows": int(len(W)), "targets": int(len(W) * 96),
                                "windows_sha256": hashlib.sha256(W.tobytes()).hexdigest(), "rows": rows}, indent=1))

if __name__ == "__main__":
    main()

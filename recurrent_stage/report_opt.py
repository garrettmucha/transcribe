"""Optimisation-stage report: U4 variants vs the plain U4 baseline, the dense D4 and the
distilled unlooped control, on paired windows with an article bootstrap.

usage: python report_opt.py <prepared dir> [dev|test ...]   -> prints markdown, writes results/summary_opt_<split>.json
"""
import json, sys
from pathlib import Path
import numpy as np

res = Path("results"); data = Path(sys.argv[1]); splits = sys.argv[2:] or ["dev", "test"]

def boot(d, art, n=2000, seed=12345):
    ids = np.unique(art)
    s = np.array([d[art == i].sum() for i in ids]); k = np.array([(art == i).sum() for i in ids])
    r = np.random.default_rng(seed).integers(0, len(ids), (n, len(ids)))
    m = s[r].sum(1) / k[r].sum(1)
    return float(np.quantile(m, 0.05)), float(np.quantile(m, 0.95))

def losses(tags, split):
    out = {}
    for t in tags:
        z = np.load(res / f"eval_{t}{split}_window_nll.npz")
        out.update({k: z[k].astype(np.float64) for k in z.files})
    return out

def coeff(run):
    return json.loads((res / run / "config.json").read_text())["n_coeff"]

def cpu(run):
    return json.loads((res / run / "metrics.json").read_text())["cpu_s"]

for split in splits:
    A = np.load(data / f"{split}_articles.npy")
    L12 = losses(["long_", "opt_"], split); L48 = losses(["xl_", "opt48_"], split)
    rows = []
    def add(stage, L, run, base, dense, ctrl=None):
        d = L[run] - L[dense]; lo, hi = boot(d, A)
        r = {"stage": stage, "run": run, "n_coeff": coeff(run), "cpu_s": cpu(run), "nll": float(L[run].mean()),
             "ppl": float(np.exp(L[run].mean())), "dppl_vs_dense": 100 * np.expm1(d.mean()),
             "dppl_vs_dense_upper95": 100 * np.expm1(hi)}
        if base and base != run:
            g = L[run] - L[base]; lo, hi = boot(g, A)
            r.update(dnll_vs_base=float(g.mean()), dnll_vs_base_lo=lo, dnll_vs_base_hi=hi, base=base)
        if ctrl:
            g = L[ctrl] - L[run]; lo, hi = boot(g, A)
            r.update(loop_adv=float(g.mean()), loop_adv_lo=lo, loop_adv_hi=hi, ctrl=ctrl)
        rows.append(r)
    for s in (1, 2):
        add("12M", L12, f"long_U4_s{s}", None, f"long_D4_s{s}", f"long_D1h_s{s}")
        add("12M", L12, f"opt_kd_s{s}", f"long_U4_s{s}", f"long_D4_s{s}", f"opt_D1hkd_s{s}")
        add("12M", L12, f"long_D1h_s{s}", None, f"long_D4_s{s}")
        add("12M", L12, f"opt_D1hkd_s{s}", f"long_D1h_s{s}", f"long_D4_s{s}")
    for v in ("kdw05", "kdw10", "pcn", "step", "all", "gate", "lr3", "lr1", "fe"):
        add("12M", L12, f"opt_{v}_s1", "long_U4_s1", "long_D4_s1")
    add("48M", L48, "xl_U4_s1", None, "xl_D4_s1", "xl_D1_s1")
    add("48M", L48, "opt48_kd_s1", "xl_U4_s1", "xl_D4_s1")
    add("48M", L48, "xl_D1_s1", None, "xl_D4_s1")
    print(f"\n### {split} ({len(A)} windows)\n")
    print("| stage | run | coeff | CPU s | NLL | PPL | dPPL% vs dense | upper95 | dNLL vs undistilled (90% CI) | loop minus control, nat (90% CI) |")
    print("|---|---|---:|---:|---:|---:|---:|---:|---|---|")
    for r in rows:
        b = f"{r['dnll_vs_base']:+.3f} ({r['dnll_vs_base_lo']:+.3f}, {r['dnll_vs_base_hi']:+.3f})" if "base" in r else ""
        c = f"{r['loop_adv']:.3f} ({r['loop_adv_lo']:.3f}, {r['loop_adv_hi']:.3f})" if "ctrl" in r else ""
        print(f"| {r['stage']} | {r['run']} | {r['n_coeff']:,} | {r['cpu_s']:.0f} | {r['nll']:.4f} | {r['ppl']:.2f} | "
              f"{r['dppl_vs_dense']:+.2f} | {r['dppl_vs_dense_upper95']:+.2f} | {b} | {c} |")
    (res / f"summary_opt_{split}.json").write_text(json.dumps(rows, indent=1))

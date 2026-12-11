"""Summarise eval_<split>.json: per-arm mean over seeds, per-seed deltas, compute."""
import json, sys
from collections import defaultdict
from pathlib import Path
split = sys.argv[1]; res = Path("results")
E = json.loads((res / f"eval_{split}.json").read_text())
by = defaultdict(list)
for r in E["rows"]:
    m = json.loads((res / r["run_id"] / "metrics.json").read_text())
    r["cpu_s"] = m["cpu_s"]; r["rel_update"] = m["rel_update_per_call"]; by[r["arm"]].append(r)
print(f"| arm | unique coeff | reduction | calls | train targets | CPU s | NLL (mean) | dPPL% vs D4 per seed | worst upper95 |")
print("|---|---:|---:|---:|---:|---:|---:|---|---:|")
out = []
for arm, rs in sorted(by.items(), key=lambda kv: sum(x["nll"] for x in kv[1]) / len(kv[1])):
    rs.sort(key=lambda x: x["seed"]); r0 = rs[0]
    row = {"arm": arm, "n_coeff": r0["n_coeff"], "reduction": 1967808 / r0["n_coeff"], "calls": r0["block_calls"],
           "targets": r0["steps"] * 1536, "cpu_s": sum(x["cpu_s"] for x in rs) / len(rs),
           "nll": sum(x["nll"] for x in rs) / len(rs), "seeds": [x["seed"] for x in rs],
           "dppl": [x.get("dppl_pct") for x in rs], "upper": max(x.get("dppl_pct_upper95", float("nan")) for x in rs)}
    out.append(row)
    print(f"| {arm} | {row['n_coeff']:,} | {row['reduction']:.2f}x | {row['calls']} | {row['targets']/1e6:.1f}M | "
          f"{row['cpu_s']:.0f} | {row['nll']:.4f} | {', '.join(f'{d:+.2f}' for d in row['dppl'])} | {row['upper']:+.2f} |")
(res / f"summary_{split}.json").write_text(json.dumps(out, indent=1))

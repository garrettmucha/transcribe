"""Emit jobs_main.json. Usage: make_jobs.py <lr> ; essential arms first for every seed, extras last."""
import json, sys
lr = float(sys.argv[1]); S = 1953
core = [("D4", "0,1,2,3", {}), ("D2", "0,1", {}), ("S2", "0,1,0,1", {}), ("U4", "0,0,0,0", {}),
        ("D1", "0", {}), ("N4a", "0,1,2,3", {"width": 138}), ("N4b", "0,1,2,3", {"width": 102}),
        ("S1", "0,1,1,2", {}), ("D3", "0,1,2", {}), ("ABBB", "0,1,1,1", {}),
        ("LR4", "0,1,2,3", {"rank": 64})]
core += [("D2h", "0,1", {"lr": 4e-3}), ("D1h", "0", {"lr": 4e-3}), ("D3h", "0,1,2", {"lr": 4e-3})]
extra = [("D2x2", "0,1", {"steps": 2 * S}), ("D2x2h", "0,1", {"steps": 2 * S, "lr": 4e-3}), ("U6", "0,0,0,0,0,0", {}), ("S2T3", "0,1,0,1,0,1", {})]
jobs = [{"run-id": f"main_{n}_s{s}", "layout": l, "seed": s, "steps": S, "lr": lr} | kw
        for group in (core, extra) for s in (1, 2, 3) for n, l, kw in group]
json.dump(jobs, open("jobs_main.json", "w"), indent=1); print(len(jobs))

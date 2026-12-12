"""Run reasoning jobs, one per listed CPU core. usage: python run_jobs.py jobs.json results 0,1"""
import json, os, subprocess, sys, time
from pathlib import Path
jobs = json.loads(Path(sys.argv[1]).read_text()); out = Path(sys.argv[2]); cores = [int(c) for c in sys.argv[3].split(",")]
out.mkdir(exist_ok=True); pending = [j for j in jobs if not (out / j["id"] / "metrics.json").exists()]; running = {}
while pending or running:
    for c in cores:
        if c not in running and pending:
            j = pending.pop(0)
            running[c] = (subprocess.Popen([sys.executable, "chain.py", "--run-id", j["id"], "--out", str(out)] + j["a"].split(),
                          stdout=open(out / (j["id"] + ".log"), "a"), stderr=subprocess.STDOUT,
                          preexec_fn=lambda c=c: os.sched_setaffinity(0, {c})), j)
    time.sleep(2)
    for c, (p, j) in list(running.items()):
        if p.poll() is not None:
            print(time.strftime("%H:%M:%S"), j["id"], "exit", p.returncode, flush=True); del running[c]

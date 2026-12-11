"""Run a list of train.py jobs, N at a time, each pinned to its own CPU set. Resumable."""
import json, os, subprocess, sys, time
from pathlib import Path
jobs = json.loads(Path(sys.argv[1]).read_text()); data = sys.argv[2]; out = sys.argv[3]
workers = [{0, 1}, {2, 3}]; running = {}
def spec(j):
    c = [sys.executable, "train.py", "--data", data, "--out", out, "--threads", "2"]
    for k, v in j.items():
        if v is True: c.append("--" + k)
        elif v is not False: c += ["--" + k, str(v)]
    return c
pending = [j for j in jobs if not (Path(out) / j["run-id"] / "metrics.json").exists()]
Path(out).mkdir(parents=True, exist_ok=True)
while pending or running:
    for w in range(len(workers)):
        if w not in running and pending:
            j = pending.pop(0)
            lf = open(Path(out) / (j["run-id"] + ".log"), "a")
            running[w] = (subprocess.Popen(spec(j), stdout=lf, stderr=subprocess.STDOUT,
                          preexec_fn=lambda w=w: os.sched_setaffinity(0, workers[w])), j)
    time.sleep(2)
    for w, (p, j) in list(running.items()):
        if p.poll() is not None:
            print(time.strftime("%H:%M:%S"), j["run-id"], "exit", p.returncode, flush=True)
            del running[w]

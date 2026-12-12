"""From-scratch CE training of one arm, deterministic batches, atomic checkpoints, auto-resume."""
import argparse, json, math, os, time, hashlib, resource
from pathlib import Path
import numpy as np, torch, torch.nn.functional as F
from model import LoopGPT

def atomic(path, fn):
    tmp = str(path) + ".tmp"; fn(tmp); os.replace(tmp, path)

@torch.no_grad()
def nll_per_window(model, W, bs=256):
    out = []
    for i in range(0, len(W), bs):
        x = torch.from_numpy(W[i:i + bs].astype(np.int64))
        lg = model(x[:, :-1])
        out.append(F.cross_entropy(lg.transpose(1, 2), x[:, 1:], reduction="none").mean(1))
    return torch.cat(out).numpy()

def batch_idx(seed, step, n, bs):
    g = np.random.default_rng([seed, step])        # same stream for every arm sharing a data seed
    return g.integers(0, n, bs)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--layout", required=True)
    ap.add_argument("--width", type=int, default=192)
    ap.add_argument("--heads", type=int, default=3)
    ap.add_argument("--rank", type=int, default=0)
    ap.add_argument("--step-emb", action="store_true")
    ap.add_argument("--per-call-norm", action="store_true")
    ap.add_argument("--gate", action="store_true")
    ap.add_argument("--reinject", action="store_true")
    ap.add_argument("--emb-rank", type=int, default=0)
    ap.add_argument("--teacher", default="", help="run dir of a frozen teacher for KD")
    ap.add_argument("--kd-w", type=float, default=0.8, help="loss = kd_w*KL(teacher||student) + (1-kd_w)*CE")
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--steps", type=int, required=True)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--wd", type=float, default=0.01)
    ap.add_argument("--warmup", type=int, default=100)
    ap.add_argument("--eval-every", type=int, default=250)
    ap.add_argument("--dev-n", type=int, default=1024)
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", default="results")
    ap.add_argument("--threads", type=int, default=2)
    a = ap.parse_args()
    assert a.steps > 0 and a.width % a.heads == 0 and a.width % 2 == 0
    torch.set_num_threads(a.threads)
    rd = Path(a.out) / a.run_id; rd.mkdir(parents=True, exist_ok=True)
    if (rd / "metrics.json").exists():
        print("already complete", a.run_id); return
    data = Path(a.data)
    train = np.load(data / "train_windows.npy", mmap_mode="r")
    dev = np.load(data / "dev_windows.npy")
    dev_small = dev[:: max(1, len(dev) // a.dev_n)][: a.dev_n]
    torch.manual_seed(a.seed)
    model = LoopGPT(a.layout, a.width, a.heads, rank=a.rank, step_emb=a.step_emb, per_call_norm=a.per_call_norm,
                    gate=a.gate, reinject=a.reinject, emb_rank=a.emb_rank)
    decay = [p for n, p in model.named_parameters() if p.ndim >= 2 and n != "step"]
    nodecay = [p for n, p in model.named_parameters() if p.ndim < 2 or n == "step"]
    teacher = None
    if a.teacher:
        from evaluate import load
        teacher, tcfg, tsha = load(Path(a.teacher))
        for p in teacher.parameters(): p.requires_grad_(False)
    opt = torch.optim.AdamW([{"params": decay, "weight_decay": a.wd},
                             {"params": nodecay, "weight_decay": 0.0}], lr=a.lr, betas=(0.9, 0.95))
    cfg = vars(a) | {"teacher_sha256": tsha if teacher is not None else None, "n_coeff": model.n_coeff(), "block_calls": model.calls(),
                     "torch": torch.__version__, "targets_per_step": a.batch * 96}
    step, cpu0, wall_prev = 0, 0.0, 0.0
    ck = rd / "checkpoint_latest.pt"
    if ck.exists():
        s = torch.load(ck, weights_only=False)
        assert s["cfg_key"] == [a.layout, a.width, a.rank, a.seed, a.steps, a.lr, a.batch]
        model.load_state_dict(s["model"]); opt.load_state_dict(s["opt"])
        step, cpu0, wall_prev = s["step"], s["cpu"], s["wall"]
        print("resumed at", step)
    else:
        atomic(rd / "config.json", lambda t: Path(t).write_text(json.dumps(cfg, indent=1)))
    log = open(rd / "train.jsonl", "a")
    t0, c0 = time.time(), time.process_time()
    def lr_at(s):
        if s < a.warmup: return a.lr * (s + 1) / a.warmup
        return a.lr * (0.05 + 0.95 * 0.5 * (1 + math.cos(math.pi * (s - a.warmup) / max(1, a.steps - a.warmup))))
    run_loss = None
    while step < a.steps:
        for g in opt.param_groups: g["lr"] = lr_at(step)
        idx = np.sort(batch_idx(a.seed, step, len(train), a.batch))
        x = torch.from_numpy(train[idx].astype(np.int64))
        lg = model(x[:, :-1])
        loss = F.cross_entropy(lg.transpose(1, 2), x[:, 1:])
        if teacher is not None:
            with torch.no_grad():
                tl = F.log_softmax(teacher(x[:, :-1]), -1)
            kl = (tl.exp() * (tl - F.log_softmax(lg, -1))).sum(-1).mean()
            loss = a.kd_w * kl + (1 - a.kd_w) * loss
        if not torch.isfinite(loss):
            json.dump({"step": step, "status": "nonfinite"}, log); log.close(); raise SystemExit("nonfinite loss")
        opt.zero_grad(set_to_none=True); loss.backward()
        gn = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0).item()
        opt.step(); step += 1
        run_loss = loss.item() if run_loss is None else 0.98 * run_loss + 0.02 * loss.item()
        if step % a.eval_every == 0 or step == a.steps:
            model.eval(); d = float(nll_per_window(model, dev_small).mean()); model.train()
            rec = {"step": step, "targets": step * a.batch * 96, "train_ema": run_loss, "dev_nll": d,
                   "grad_norm": gn, "wall": wall_prev + time.time() - t0, "cpu": cpu0 + time.process_time() - c0}
            log.write(json.dumps(rec) + "\n"); log.flush(); print(a.run_id, rec, flush=True)
            st = {"model": model.state_dict(), "opt": opt.state_dict(), "step": step, "cpu": rec["cpu"],
                  "wall": rec["wall"], "cfg_key": [a.layout, a.width, a.rank, a.seed, a.steps, a.lr, a.batch]}
            atomic(ck, lambda t: torch.save(st, t))
    model.eval()
    trace = []
    with torch.no_grad():
        model(torch.from_numpy(dev_small[:64, :-1].astype(np.int64)), trace=trace)
    full = nll_per_window(model, dev[: 8192])
    w = {k: v.numpy().astype(np.float16) for k, v in model.state_dict().items()}
    atomic(rd / "final_fp16.npz", lambda t: np.savez(open(t, "wb"), **w))
    sha = hashlib.sha256((rd / "final_fp16.npz").read_bytes()).hexdigest()
    m = cfg | {"status": "complete", "dev_nll_8192w": float(full.mean()), "dev_ppl": float(np.exp(full.mean())),
               "dev_small_nll": float(nll_per_window(model, dev_small).mean()),
               "rel_update_per_call": trace, "wall_s": wall_prev + time.time() - t0,
               "cpu_s": cpu0 + time.process_time() - c0, "weights_sha256": sha,
               "fp16_bytes": 2 * model.n_coeff(),
               "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}
    atomic(rd / "metrics.json", lambda t: Path(t).write_text(json.dumps(m, indent=1)))
    ck.unlink(missing_ok=True)
    print("DONE", a.run_id, m["n_coeff"], m["dev_nll_8192w"], m["wall_s"], flush=True)

if __name__ == "__main__":
    main()

# recurrent_stage — from-scratch shared-core recurrence screen (2026-12-11)

**Status: partial.** The handoff's Phase 0 / Phase A (warm-start recurrence on teachers 901/902
and their 8x students) was **not run**: the project archives were not reachable from this
session. Nothing from the earlier program was reconstructed. What was run is the
archive-independent Phase B2/B4 screen described in `PLAN.md` (protocol + 3 logged amendments).

Not comparable to earlier project numbers: new 1024-token BPE tokenizer, fast.ai WikiText-103
mirror, FP32 training, no quantisation. "vs D4" = same-seed dense 4-block model, same batches.
The 8x packed-storage target is **not tested** here; only the unique-coefficient axis is.

## Results on the locked test set (56 articles, 432,672 targets, scored once after hashes were frozen)

12.0M training targets, seeds 1 and 2 (`results/table_long_test.md`):

| arm | layout | unique coeff | reduction | calls | CPU s | dPPL% vs D4 (s1, s2) | worst upper95 |
|---|---|---:|---:|---:|---:|---|---:|
| D4 | 0,1,2,3 | 1,967,808 | 1.00x | 4 | 2279 | 0, 0 | — |
| **S2** (looped) | 0,1,0,1 | 1,082,304 | 1.82x | 4 | 2258 | +9.52, +7.70 | +10.07 |
| D2 (lr 2e-3) | 0,1 | 1,082,304 | 1.82x | 2 | 1261 | +12.25, +9.54 | +12.85 |
| D2h (lr 4e-3) | 0,1 | 1,082,304 | 1.82x | 2 | 1366 | +13.46, +13.51 | +14.18 |
| **U4** (looped) | 0,0,0,0 | 639,552 | 3.08x | 4 | 2165 | +15.58, +15.79 | +16.63 |
| D1h (lr 4e-3) | 0 | 639,552 | 3.08x | 1 | 823 | +25.40, +23.98 | +26.33 |

Looped minus best equal-coefficient shallow control (nat, positive = loop better):
S2: 0.025, 0.017 (test); 0.025, 0.015 (dev). U4: 0.082, 0.068 (test); 0.077, 0.069 (dev).

3.0M training targets, seeds 1-3 (`results/table_main_test.md`): no looped arm beat its best
control by 0.02 nat in all seeds (S2: -0.039, -0.014, -0.024; U4: -0.006, -0.009, +0.017;
ABBB: -0.009, -0.004, -0.025; S1: +0.019, -0.013, +0.011). Narrow (N4a/N4b) and low-rank (LR4)
4-block controls were clearly worse than both looped and shallow models. A 2-block model given
2x the tokens (D2x2, 2 seeds) beat D4 by 16-18% PPL, i.e. the 3M regime is data-limited.

## Decision against the pre-registered rule

- **H2 at 3.1x fewer coefficients (U4 vs D1): supported in both 12M seeds** (margin ~0.07-0.08
  nat), not at 3M. Only 2 seeds; the plan's standard is 3.
- **H2 at 1.8x (S2 vs D2): not met.** Seed 2 margin is 0.015-0.017 < 0.02.
- **Structural <=10% gate: not met.** S2 is +9.52% / +7.70% but the worst one-sided upper bound is
  +10.07%. U4 is ~+16%.
- The looping advantage grows with training budget (absent at 3M, present at 12M).
- **Compute is not matched.** Looped arms use ~1.8x (S2 vs D2) and ~2.6x (U4 vs D1h) the training
  CPU of their controls, and 2-4x the block calls at inference. No equal-compute control was run
  at 12M; at 3M, doubling the control's tokens helped far more than looping.

## Limitations

- LRs were chosen on a 651-step seed-0 screen and reused for 12M runs; D1 was run only at 4e-3 at
  12M; D2's optimum may lie above 4e-3 at short budgets.
- No 3-block-budget (S1/D3), narrow or low-rank controls at 12M. Extra-compute arms (U6, S2T3) are
  seed 1 only, 3M only: U6 +4.3% and S2T3 +1.7% vs D4 on test, at 1.5-1.8x D4's CPU.
- Models remain undertrained at 12M targets; dev and test are the same corpus family as train.
- No quantisation, no KD, no gates/reinjection, no timing benchmark, no adaptive depth.
- An orchestration error left the machine idle for ~100 min mid-session; no results were affected.

## Reproduce

```
pip install torch==2.7.1 numpy==2.3.5 tokenizers      # Python 3.13 was used
python prep_data.py --src <wikitext-103 dir from s3.amazonaws.com/fast-ai-nlp/wikitext-103.tgz> --out <prepared>
python test_model.py
python run_queue.py jobs_lr.json <prepared> results    # then jobs_main.json, jobs_long.json
python evaluate.py --split dev --data <prepared> --prefix long_   # test split refuses to re-run
python aggregate.py long_dev
```
`data/manifest.json` holds window SHA-256s; `results/final_lock.json` the frozen weight hashes.
FP16 weights are committed for the 12 `long_*` runs only (others retrain deterministically
from seed; batch order is a pure function of seed and step).

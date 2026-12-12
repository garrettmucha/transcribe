# recurrent_stage — from-scratch shared-core recurrence screen (2026-12-11)

**Status: partial.** The handoff's Phase 0 / Phase A (warm-start recurrence on teachers 901/902
and their 8x students) was **not run**: the project archives were not reachable from this
session. Nothing from the earlier program was reconstructed. What was run is the
archive-independent Phase B2/B4 screen described in `PLAN.md` (protocol + 7 logged amendments),
plus an exploratory optimisation of the one-block x4 looped model (section below).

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

## 48.0M training targets, seed 1 only — exploratory (`results/table_xl_test.md`)

Run after the test results above were known (amendment 4), on an enlarged training pool
(51.5M targets, same tokenizer, identical dev/test). Test, PPL vs same-run D4:

| arm | unique coeff | calls | CPU s | test NLL | dPPL% vs D4 | upper95 | D4-relative gap at 12M (s1) |
|---|---:|---:|---:|---:|---:|---:|---:|
| D4 | 1,967,808 | 4 | 8596 | 2.7941 | 0 | — | — |
| **S2** (looped) | 1,082,304 | 4 | 8438 | 2.8877 | +9.82 | +10.39 | +9.52 |
| D2 | 1,082,304 | 2 | 4972 | 2.9457 | +16.37 | +17.31 | +12.25 |
| **U4** (looped) | 639,552 | 4 | 8358 | 2.9967 | +22.46 | +23.33 | +15.58 |
| D1 (2e-3) | 639,552 | 1 | 3462 | 3.1055 | +36.54 | +38.19 | — |
| D1h (4e-3) | 639,552 | 1 | 3586 | 3.1136 | +37.64 | +39.42 | +25.40 |

- Absolute test PPL fell for every model (D4 21.6 -> 16.3; S2 23.5 -> 17.9 vs 12M seed 1).
- Looped minus best equal-coefficient control: S2 0.058 nat, U4 0.109 nat (12M: 0.025, 0.082).
  The looping advantage keeps growing with training.
- Gaps to D4 do **not** shrink with training: S2 stays ~+10% (gate still narrowly missed on the
  upper bound); U4 and the shallow controls fall further behind as D4 uses its capacity.
- Single seed; different training pool from the 12M stage, so the 12M->48M trend is indicative only.

## Optimising the one-block x4 looped model (U4) — exploratory (`results/report_opt.md`)

Run after all test results above were known (amendments 5-7); variants were selected on dev only,
hashes frozen, then test scored once. Layout stays `0,0,0,0`, all variants <= 655,936 coefficients.

Screen at 12.0M targets, seed 1 (dev NLL change vs plain U4, nat; negative = better):

| change | dev | test |
|---|---:|---:|
| **distillation from the dense D4** (0.8 KL + 0.2 CE, T=1) | **-0.065** | **-0.062** |
| distillation weight 0.5 / 1.0 | -0.049 / -0.031 | -0.044 / -0.029 |
| per-call LayerNorm gains | +0.001 | -0.001 |
| per-call step embeddings | +0.002 | +0.004 |
| step + norm gains + gates together | +0.003 | +0.007 |
| per-call residual gate + h0 reinjection | +0.011 | +0.008 |
| lr 3e-3 / 1e-3 (instead of 2e-3) | +0.013 / +0.063 | +0.013 / +0.061 |
| factorised embedding (rank 96), block widened to 208 | +0.090 | +0.085 |

Only distillation helps. Selected configuration: U4 + distillation (weight 0.8). Test results:

| budget | model | coeff | CPU s | test NLL | PPL | dPPL% vs D4 | upper95 |
|---|---|---:|---:|---:|---:|---:|---:|
| 12M s1 | U4 | 639,552 | 2245 | 3.2160 | 24.93 | +15.58 | +16.30 |
| 12M s1 | **U4 + KD** | 639,552 | 2638 | 3.1535 | 23.42 | **+8.58** | **+9.15** |
| 12M s1 | D1h + KD (unlooped control) | 639,552 | 1375 | 3.2277 | 25.22 | +16.94 | +17.87 |
| 12M s2 | U4 | 639,552 | 2084 | 3.2217 | 25.07 | +15.79 | +16.63 |
| 12M s2 | **U4 + KD** | 639,552 | 2652 | 3.1633 | 23.65 | **+9.22** | **+9.81** |
| 12M s2 | D1h + KD (unlooped control) | 639,552 | 1390 | 3.2253 | 25.16 | +16.21 | +17.06 |
| 48M s1 | U4 | 639,552 | 8358 | 2.9967 | 20.02 | +22.46 | +23.33 |
| 48M s1 | **U4 + KD** | 639,552 | 10271 | 2.9575 | 19.25 | +17.75 | +18.68 |

- At 12M targets the distilled one-block x4 model is within 10% of its dense teacher in both
  seeds, including the one-sided 95% upper bound, at 3.08x fewer coefficients. This is the first
  configuration here that clears the structural gate's numbers, with these caveats: the teacher
  is this session's from-scratch D4 (not teachers 901/902), it is undertrained at 12M, two seeds
  (the plan asks for three), the stage is exploratory, and nothing is quantised.
- **It does not hold at 48M**: distillation gains 0.039 nat there (0.062 / 0.058 at 12M) and the
  gap to D4 stays at +17.75% (single seed). The gain shrinks as the training budget grows.
- Distillation is not specific to looping: the unlooped one-block control gains the same amount
  (0.070 / 0.065 nat). The looped-minus-unlooped margin is unchanged with both sides distilled
  (0.074 / 0.062 nat, vs 0.082 / 0.068 without).
- Cost: one extra no-grad D4 forward per step, +17-27% training CPU; inference is unchanged.
- The dense D4 was not self-distilled, so "vs D4" compares a distilled student with an
  undistilled teacher (as the handoff's gate does).
- Learned gate values (`opt_gate_s1`): alpha 0.32, 0.88, 1.95, 1.38; beta 0, 0.24, 0.25, -0.55.
  The model uses per-pass scaling when given it, with no measurable benefit.

## More loops at training time — exploratory (amendment 8; `results/eval_long_Utest.json`)

One block looped 4, 8, 16, 24 times; 12.0M targets, seed 1, lr 2e-3 (not re-tuned), no distillation.

| loops | coeff | CPU s | dev NLL | test NLL | test PPL | dPPL% vs D4 | upper95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 | 639,552 | 2,245 | 3.3131 | 3.2160 | 24.93 | +15.58 | +16.30 |
| 8 | 639,552 | 4,545 | 3.3237 | 3.2257 | 25.17 | +16.70 | +17.54 |
| 16 | 639,552 | 8,284 | 3.4577 | 3.3575 | 28.72 | +33.15 | +34.53 |
| 24 | 639,552 | 12,487 | 3.5375 | 3.4319 | 30.94 | +43.44 | +45.16 |

More loops did not lower perplexity: 8 is level with 4 at twice the compute, 16 and 24 are much
worse. In the 16- and 24-loop models passes 3 onward each change the hidden state by only 5-9%
(`rel_update_per_call` in `metrics.json`), i.e. the extra passes are close to idle. Caveats: single
seed; the lr and init scaling were not re-tuned for deep unrolls, so part of the loss at 16-24 is
likely optimisation; test was scored with tag `long_U` (which re-scores the frozen `long_U4` runs)
instead of the `loops_` tag named in the amendment.

## Synthetic reasoning comparison — exploratory (`reasoning/`, `reasoning/results/table.md`)

Pointer chasing: the input lists the 20 edges of a random cycle, then a start node; the answer
is the node k hops on. Trained on k = 1..8 (all 8 supervised per example), tested on k = 1..16
with 2,000 fresh examples (chance ~5%). Two seeds; width 64 unless stated. Design and the pilots
that shaped it are in `PLAN.md` amendment 9.

| model | coeff | steps | hops solved (>= 99%) | seeds |
|---|---:|---:|---|---|
| looped block, one call per hop, no written steps | 57,152 | 6,000 | 1-16 (all, incl. 9-16 never trained) | 2/2 |
| dense 4-block, written steps (chain of thought) | 204,992 | 3,000 | 1-16 | 2/2 |
| looped x4, written steps | 57,152 | 3,000 | 1-16 | 2/2 |
| dense 4-block, direct answer | 204,992 | 12,000 | 1 only | 2/2 |
| looped x4 fixed, direct answer | 57,152 | 12,000 | 1 only; 8 or 16 calls at test: worse | 2/2 |
| 8 untied blocks, one block per hop | 402,112 | 12,000 | 1-2 (seed 1), 1 (seed 2) | — |
| looped block, width 128, one call per hop | 212,608 | 6,000 | none (chance) | 0/2 |

- A looped block whose number of calls scales with the problem solves every length, including
  twice the trained length, with no written steps and the fewest coefficients.
- Weight tying is the cause: the untied 8-block model with the identical readout learned at most
  two hops in twice the steps. A fixed number of loops gives no benefit over the dense model.
- Written steps solve the task for dense and looped models alike, and train fastest.
- The width-128 looped model learned nothing on either seed: the latent-loop result is sensitive
  to settings (same lr 2e-3, not re-tuned). Failures here mean "not learned within the budget".
- One toy task, tiny models, two seeds; this says nothing direct about language modelling.

## Decision against the pre-registered rule (3M and 12M stages)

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
- No quantisation, no timing benchmark, no adaptive depth. KD and gates/reinjection were tried
  only on U4 (section above), not on S2 or the 2-block controls; no hidden-state matching.
- An orchestration error left the machine idle for ~100 min mid-session; no results were affected.

## Reproduce

```
pip install torch==2.7.1 numpy==2.3.5 tokenizers      # Python 3.13 was used
python prep_data.py --src <wikitext-103 dir from s3.amazonaws.com/fast-ai-nlp/wikitext-103.tgz> --out <prepared>
python test_model.py
python run_queue.py jobs_lr.json <prepared> results    # then jobs_main.json, jobs_long.json, jobs_xl.json,
                                                       # jobs_opt.json, jobs_opt2.json (edit the prepared_big path)
python evaluate.py --split dev --data <prepared> --prefix long_   # test split refuses to re-run
python aggregate.py long_dev
python evaluate.py --split dev --data <prepared> --prefix opt_ --ref "long_D4_s{seed}"
python report_opt.py <prepared> dev test             # optimisation-stage tables
```
`data/manifest.json` holds window SHA-256s; `results/final_lock.json` the frozen weight hashes.
FP16 weights are committed for the 15 `long_*`, 6 `xl_*` and 14 `opt*` runs only (others retrain deterministically
from seed; batch order is a pure function of seed and step).

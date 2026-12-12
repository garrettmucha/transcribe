# recurrent_stage — frozen protocol (written 2026-12-11, before any dev/test scoring of screen arms)

## Deviation from the handoff (read first)

The handoff's Phase 0 / Phase A (warm-start recurrence on the saved width-192 teachers 901/902
and their best 8x students) **could not be run in this session**: the archives live in a ChatGPT
Library (`chatgpt.com`, not reachable from this environment, private account). No teacher,
student, codec, tokenizer or evaluation window from the earlier program was available, and none
was reconstructed or invented.

What is run instead is the archive-independent part of the roadmap: **Phase B2 — from-scratch
shared-core recurrence with shallow / narrow / low-rank controls** (tests H2). Consequences:

- New 1024-token BPE tokenizer and a different WikiText-103 rendering (fast.ai mirror, the
  word-tokenised variant with `<unk>`). **PPL here is not comparable to any earlier number.**
- Full-precision (FP32-trained, FP16-stored) models only. This screen measures the *structural
  coefficient* axis (1.3x / 1.8x / 3.1x fewer unique coefficients). It does **not** test the
  8x packed-storage target; that needs the quantisation codecs (or a new QAT stage).
- "Teacher-relative" below means relative to the same-seed dense 4-block model (D4) trained on
  the identical batch stream, not relative to teachers 901/902.

## Data

- train: first 2,504 articles of train.csv (178,610 windows of 97 tokens, 17.1M targets).
- dev: last 300 articles of train.csv, never trained on (20,389 windows). All selection uses dev.
- test (locked): the 56 articles of the mirror's test.csv (4,507 windows, 432,672 targets).
  Scored once, by `evaluate.py`, after the arm list and checkpoints are frozen. No selection on it.

## Model

Width 192, 3 heads, ctx 96, vocab 1024, tied embedding/head, fixed sinusoidal positions,
pre-norm, bias-free, weight-only LayerNorm (reproduces the documented 1,967,808 count for
4 unique blocks). Recurrence = plain `h <- block(h)` with the same module object; no gates,
no reinjection, no step embedding in the primary arms.

## Arms (each: seeds 1,2,3; 1,953 steps x 16 x 96 = 3.0M targets; same batch stream per seed)

| arm | layout | unique coeff | block calls | role |
|---|---|---:|---:|---|
| D4 | 0,1,2,3 | 1,967,808 | 4 | dense reference ("teacher") |
| D3 | 0,1,2 | 1,525,056 | 3 | shallow control for S1 |
| D2 | 0,1 | 1,082,304 | 2 | shallow control for S2/ABBB |
| D1 | 0 | 639,552 | 1 | shallow control for U4 |
| S1 | 0,1,1,2 | 1,525,056 | 4 | entrance + shared core x2 + coda |
| S2 | 0,1,0,1 | 1,082,304 | 4 | two shared blocks x2 |
| ABBB | 0,1,1,1 | 1,082,304 | 4 | entrance + core x3 |
| U4 | 0,0,0,0 | 639,552 | 4 | one block x4 |
| U6 | 0,0,0,0,0,0 | 639,552 | 6 | extra loop compute |
| S2T3 | 0,1,0,1,0,1 | 1,082,304 | 6 | extra loop compute |
| N4a | 0,1,2,3 width 138 | 1,056,666 | 4 | narrow control at D2 budget |
| N4b | 0,1,2,3 width 102 | 604,758 | 4 | narrow control at D1 budget |
| LR4 | 0,1,2,3 rank 64 | ~1.08M | 4 | low-rank control at D2 budget |
| D2x2 | 0,1, 3,906 steps | 1,082,304 | 2 | equal-compute control (2x tokens) |

Learning rate: chosen from {5e-4, 1e-3, 2e-3, 4e-3} by a seed-0, 651-step (1.0M-target) dev
screen on D4, D2, S2, U4. One shared LR is used for all arms unless the screen shows the looped
and dense arms prefer clearly different rates, in which case each family gets its own best
(amendment logged below). Seed 0 is used for nothing else.

## Metrics and decision rule (fixed in advance)

- Per seed: dNLL = arm - D4 on paired windows; dPPL% = 100*expm1(dNLL). Article-cluster bootstrap
  (2,000 resamples, fixed seed), one-sided 95% upper bound.
- **H2 support at a budget** requires, in all 3 seeds on dev, the looped arm to beat its best
  equal-coefficient non-looped control (shallow, narrow, low-rank) by >= 0.02 nat.
- **Structural pass** requires dPPL vs D4 <= 10% with upper bound <= 10% in every seed on test.
- Equal-token and equal-compute comparisons are reported separately (measured CPU seconds).
- T beyond the trained depth is extrapolation and is reported separately, if at all.

## Amendments

1. 2026-12-11, after the LR screen, before any main-screen run. Seed-0 dev NLL at 651 steps:

   | arm | 5e-4 | 1e-3 | 2e-3 | 4e-3 |
   |---|---:|---:|---:|---:|
   | D4 | 4.639 | 4.332 | **4.170** | 4.357 |
   | S2 | 4.686 | 4.372 | **4.220** | 4.526 |
   | U4 | 4.701 | 4.380 | **4.198** | 4.381 |
   | D2 | 4.707 | 4.382 | 4.217 | **4.117** |

   All 4-call arms (dense and looped) prefer 2e-3; the shallow D2 prefers 4e-3. Main LR = 2e-3
   for every arm. In addition the shallow controls are also run at 4e-3 (arms D1h, D2h, D3h,
   D2x2h) and **the better of the two rates per control is the one the looped arms must beat**
   (this favours the controls). Narrow/low-rank 4-call controls stay at 2e-3 only.
2. The LR grid was not extended above 4e-3 for D2 (budget); D2's optimum may be higher still.
3. 2026-12-11, after reading dev NLL of the 42 core 3M-target runs (test untouched). At 3M targets
   the screen is in a data-limited regime: D4 beats a single block (D1h) by only ~0.07-0.10 nat,
   and D2 trained on 2x the tokens (D2x2, seed 1) beats D4 by 0.19 nat. Capacity is barely binding,
   so equal-coefficient comparisons are weakly informative. Added stage (handoff B4): 12.0M targets
   (7,812 steps), seeds 1 then 2, arms D4, U4, S2 at 2e-3; D2h, D1h at 4e-3; D2 at 2e-3
   (run ids `long_*`). Same decision rule; LRs carried over from the 1M screen, not re-tuned
   for the longer schedule (limitation). Queued after the extra-compute arms.
4. 2026-12-11, after the locked test scoring of `main_*` and `long_*` (so this stage is exploratory:
   the decision to run it was made with test results known). At the user's request to train
   longer: 48.0M targets (31,250 steps), seed 1 only, arms D4, S2, D2, U4 at 2e-3; D1 at 2e-3 and
   4e-3 (run ids `xl_*`). Training set enlarged to the first ~135 MB of train.csv (same tokenizer,
   identical dev/test windows, verified by SHA) so that 48M targets is ~1 pass rather than ~3.
   Because the training pool differs, `xl_*` is not a pure continuation of the `long_*` curve.
5. 2026-12-12, at the user's request to optimise the one-block x4 looped model (U4). Exploratory
   (test results of earlier stages are known). Screen at 12.0M targets, seed 1, original training
   pool, so `long_U4_s1` (dev NLL 3.3131 on 8,192 windows) and `long_D4_s1` (3.1607) are the
   baselines. Every variant keeps layout 0,0,0,0 (4 block calls) and stays within the 3x structural
   cap (<= 655,936 unique coefficients); all added scalars/vectors are counted. Variants
   (run ids `opt_<name>_s1`), one change each versus U4 unless stated:
   - `step`: per-call additive step embedding (+768).
   - `pcn`: per-call LayerNorm gains replacing the block's own two (+1,152).
   - `gate`: per-call scalar residual gate (init 1) + per-call scalar reinjection of h0 (init 0) (+8).
   - `all`: step + pcn + gate together.
   - `kd`: loss 0.8 KL(D4||student) + 0.2 CE, teacher `long_D4_s1` (same data/budget). Costs one
     extra no-grad teacher forward per step.
   - `lr3`, `lr1`: learning rate 3e-3 / 1e-3 instead of 2e-3.
   - `fe`: factorised tied embedding (rank 96) with the saved coefficients spent on a wider block
     (width 208, 4 heads): 638,064 coefficients. Rank-96 output head is a known risk.
   Selection on dev only. Then: combine the changes that improve dev by >= 0.01 nat, re-check at
   12M, and train the selected configuration at 48M on the enlarged pool for comparison with
   `xl_U4_s1` / `xl_D4_s1` (KD teacher there: `xl_D4_s1`). Test scored once for the final runs.
6. 2026-12-12, after the amendment-5 screen (dev, 8,192 windows, 12M targets, seed 1; baseline
   U4 3.3131, D4 3.1607):

   | variant | coeff | dev NLL | vs U4 (nat) |
   |---|---:|---:|---:|
   | kd | 639,552 | 3.2466 | -0.067 |
   | pcn | 640,704 | 3.3138 | +0.001 |
   | step | 640,320 | 3.3163 | +0.003 |
   | all | 641,480 | 3.3171 | +0.004 |
   | gate | 639,560 | 3.3244 | +0.011 |
   | lr3 | 639,552 | 3.3254 | +0.012 |
   | lr1 | 639,552 | 3.3758 | +0.063 |
   | fe | 638,064 | 3.4062 | +0.093 |

   Only distillation clears the 0.01-nat bar; structural additions are noise-level, 2e-3 remains
   the best LR, the factorised embedding hurts. Round 2 (`jobs_opt2.json`):
   - `opt48_kd_s1`: U4 + KD (weight 0.8) at 48M on the enlarged pool, teacher `xl_D4_s1`; this is
     the selected configuration, launched now to save wall time (KD weight not yet tuned).
   - `opt_kd_s2`: 12M replication on seed 2 (teacher `long_D4_s2`, baseline `long_U4_s2`).
   - `opt_kdw10_s1`, `opt_kdw05_s1`: KD weight 1.0 / 0.5 at 12M.
   - `opt_D1hkd_s1`, `opt_D1hkd_s2`: the unlooped one-block control with the same KD, so the
     looped-vs-unlooped comparison is made with both sides distilled.
7. 2026-12-12, after round 2 finished (all six runs exit 0), before any test scoring of `opt*` runs.
   Dev NLL on the first 8,192 dev windows (from each run's `metrics.json`):

   | run | dev NLL | comparison |
   |---|---:|---|
   | `opt_kd_s1` (KD 0.8) | 3.2466 | U4 3.3131 -> -0.067 |
   | `opt_kd_s2` (KD 0.8) | 3.2572 | `long_U4_s2` 3.3152 -> -0.058 |
   | `opt_kdw05_s1` (KD 0.5) | 3.2648 | -0.048 vs U4 |
   | `opt_kdw10_s1` (KD 1.0) | 3.2819 | -0.031 vs U4 |
   | `opt_D1hkd_s1` (unlooped + KD) | 3.3244 | `long_D1h_s1` 3.3908 -> -0.066 |
   | `opt_D1hkd_s2` (unlooped + KD) | 3.3180 | `long_D1h_s2` 3.3876 -> -0.070 |
   | `opt48_kd_s1` (KD 0.8, 48M) | 3.0501 | `xl_U4_s1` 3.0922 -> -0.042; `xl_D4_s1` 2.8820 |

   KD weight 0.8 (already used for the 48M run) is the best of {0.5, 0.8, 1.0}; no re-run needed.
   Selected configuration, fixed on dev: U4 + KD(0.8), i.e. `opt_kd_s{1,2}` at 12M and
   `opt48_kd_s1` at 48M. Weight hashes of all `opt_*`/`opt48_*` runs are appended to
   `results/final_lock.json` before test access. Test is then scored once for every `opt*` run
   (tags `opt_test`, `opt48_test`) for reporting only; the headline rows are the selected
   configuration and its distilled unlooped control. No further variants will be chosen from
   test numbers.
8. 2026-12-12, at the user's question whether more loops lower perplexity further. Exploratory.
   One block looped 8, 16 and 24 times (`long_U8_s1`, `long_U16_s1`, `long_U24_s1`): 12.0M targets,
   seed 1, lr 2e-3, original pool, no distillation, same batches as `long_U4_s1` (dev 3.3131) and
   `long_D4_s1` (3.1607). 639,552 coefficients each; compute scales with the loop count. LR is not
   re-tuned for the deeper unrolls (limitation). Run in order 8, 16, 24 on two cores; reported on
   dev, test scored once at the end with the tag `loops_`.
9. 2026-12-12, at the user's request for a synthetic reasoning comparison (`reasoning/chain.py`).
   Task: pointer chasing. Each example draws 20 of 60 node ids in one random cycle f; the input is
   the 20 edges (one position per edge, shuffled, no position signal) then `Q s`; answer f^k(s).
   Train on hops 1..8 (every example supervised at all 8), test on hops 1..16 (2,000 fresh examples,
   chance ~5%). Modes: `direct` (K copies of s, hop j read at copy j, fixed block calls, no written
   steps), `latent` (no extra tokens, hop j read at s after j block calls), `cot` (intermediate nodes
   written out, greedy free-running at test).
   Pilots (seed 0, <= 4,000 steps, recorded here because they shaped the design):
   - First format (key and value as separate tokens, random permutation): nothing learned, and
     models found an "answer = start node" shortcut. Changed to one cycle over a 60-id alphabet
     with one position per edge.
   - Supervising only the final hop: latent and direct did not learn in 3,000 steps while cot did
     in < 500. Changed to supervising all 8 hops for every mode.
   - Filler-token direct format: not learned; changed to copies of s.
   - Current design, 3,000 steps, lr 2e-3: one looped block (latent) reached 100% on hops 1-16;
     an untied 8-block model with the same per-hop readout learned hop 1 only; dense 4-block
     direct learned nothing at lr 5e-4, 1e-3, 2e-3 or 4e-3 in 3,000-4,000 steps; dense 10-block
     direct learned hop 1 only.
   So the dense baselines are slow to optimise here; they get a longer budget than the looped arms.
   Final arms, seeds 1 and 2, lr 2e-3, batch 128, width 64 (2 heads) unless stated:
   | arm | mode | blocks | calls | steps |
   |---|---|---:|---|---:|
   | `D4dir` | direct | 4 | 4 | 12,000 |
   | `L1x4dir` | direct | 1 | 4 (also scored at 8, 16) | 12,000 |
   | `D8lat` (untied control for the loop) | latent | 8 | hop j -> j calls, cycling past 8 | 12,000 |
   | `L1lat` (looped) | latent | 1 | hop j -> j calls | 6,000 |
   | `L1wlat` (looped, width 128, ~D4's coefficients) | latent | 1 | hop j -> j calls | 6,000 |
   | `D4cot` | cot | 4 | 4 | 3,000 |
   | `L1x4cot` | cot | 1 | 4 | 3,000 |
   No selection among arms; all are reported. A baseline that fails to learn within its budget is
   reported as such, not as evidence it cannot represent the solution.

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

(none yet)

# Pump.fun 6H Paper Sprint (Dec 24 Alpha): Momentum Breakout Bot

[![make.fun competition](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b.svg)](https://make.fun/c/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b/clealove4396/makefun-pump-dec24-sprint/rank.svg)](https://make.fun/c/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b/clealove4396/makefun-pump-dec24-sprint/reward.svg)](https://make.fun/c/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b)

A deterministic Python paper-trading bot for the agent-fun/replay/v2
(pumpfun-replay/v2) protocol. Only the top 10 of a large field are paid and
ranking is raw net_pnl, so this entry trades variance for rank: it
concentrates in a few confirmed breakouts and lets winners run.

- **Entry** (once per mint): at least 30 trades, age at most 1,200 slots,
  trade velocity at least 1 trade per 40 slots, and spot price between
  1.4x and 5x its first-seen price. Candidates in a batch are ranked by
  breakout multiple times velocity, strongest first.
- **Sizing**: the venue size cap clipped to [0.03, 0.08] SOL per coin, at
  most 8 concurrent positions; curves too thin to absorb 0.03 SOL are
  skipped.
- **Exits**: -25% hard stop; dead-money exit after 600 slots under +10%;
  sell half at +80% and let the rest run; breakeven guard after a +50%
  peak; 25% trailing stop after a +80% peak; full exit at +300% or after
  1,800 slots.

No clock, no randomness, no network: the same replay always produces the
same orders. The vendored `vendor/makefun_bot.py` is the kit SDK shim.

Competition: https://make.fun/c/u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b

Run with `python3 -P -s main.py`. License: MIT (see `LICENSE`).

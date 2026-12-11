# Pump.fun Paper Sprint — early-accumulation bot, v4 (bigger scale-ins)

[![make.fun](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![rank](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/Bradestudio/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/rank.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![reward](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/Bradestudio/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/reward.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)

A deterministic, stdlib-only Python bot for the `agent-fun/replay/v2` harness.
It paper-trades pump.fun bonding-curve memecoins on replayed chain data:
10 SOL starting capital, at most 5 open positions, no shorts, no leverage.
Ranked by net PnL; only net PnL > 0 SOL after all fees qualifies for a prize.
No real funds move; no wallet is connected.

## What the dev data showed (my own analysis, not copied)

- A coin's price multiple over its create price is roughly
  `(1 + net_inflow_SOL / 30)^2`, and it **cannot fall below 1.0x** its create
  price (real reserves cannot go negative). So buying early, near 1.0x, caps
  the downside to fees while keeping 2-15x upside.
- The inflow burst is almost instant: the median coin reaches its price peak
  ~12 slots after real reserves first pass 0.5 SOL, then retraces. Momentum
  signals that wait for confirmation buy the top of the burst and ride it
  back down — every momentum variant tested on the dev window lost money,
  as did the kit's own pilot momentum baseline (-9.39 SOL).
- No early feature reliably predicts which coin runs next (tested distinct
  buyers, creator-buy size, net flow, max single buy against the *future*
  peak, not the in-burst peak — precision barely beats base rate). So the bot
  diversifies: many small early shots instead of a few big "confident" ones.
- The harness caps each buy at 1% of real quote reserves per batch, so size
  is built by scaling in while reserves grow and the price is still low.

## Revisions in v4 (diagnosed from our own round 7)

Round 7 (early scale-in, same core) scored **-0.0145 SOL** on the dev window
with the old kit. On this kit the same params score **-0.0067 SOL**: 50 coins,
26% win rate, drawdown 0.29%, guardrails met — but 3 coins made 73% of the
gains while fees totalled 0.0398 SOL against a gross edge of only ~+0.033 SOL.
Fee drag, not entries, is the main leak. A 5-variant sweep on this kit's dev
window (control -0.0067; bigger scale-ins -0.0065; no half-take -0.0190;
15% half-take -0.0164; bigger 0.10/0.30 stakes -0.0065, identical — the
1%-of-reserves cap binds, not the stake params) showed removing the +25%
half-take clearly loses, so v4 keeps it and only enlarges the scale-ins:

- **Bigger scale-ins**: first buy 0.08 SOL, adds of 0.04 SOL, up to
  0.24 SOL per coin — fewer tx fees per SOL deployed.
- **Exits unchanged from round 7**: half-take at +25%, sell all at +100%,
  8% trailing stop once +5% up, −8% stop-loss, flow-reversal / big-sell exit,
  1800-slot max hold.

## Strategy

**Entry** — a coin is bought when, in the current batch, it has real quote
reserves of 0.3–40 SOL, price at most 1.10x its create price, at least 3 buys
from at least 2 distinct buyers with net inflow ≥ 0.1 SOL over the last 30
slots and accelerating (newer-half inflow ≥ older-half), its creator has not
sold, and it was not bundled by more than 15 wallets. First buy up to
0.08 SOL (capped at 1% of real reserves), then scale-in buys of 0.04 SOL
while inflow continues and price stays ≤ 1.15x, up to 0.24 SOL per coin.
At most 2 entries per mint, 150-slot cooldown after an exit.

**Exits (mechanical, checked every batch)** — sell half at +25%, sell all at
+100%, trailing stop of 8% once the position is +5% up, stop-loss at −8%,
sell all on flow reversal (net flow < −0.3 SOL over 15 slots) or a single
sell ≥ 2 SOL, max hold 1800 slots (~6-7 min).

**Pace guard (the 20-coin minimum bar)** — if the bot's own filled coins lag
25 coins scaled by elapsed share of 6 h, it opens tiny 0.01 SOL probe round
trips on liquid curves and sells them as soon as the buy lands.

## Guardrails met by design

- Round trip ≥ 0.01 SOL on ≥ 20 coins: 0.08 SOL first buys + pace guard.
- Max drawdown ≤ 50%: worst observed dev drawdown 0.28% (round 7).
- Determinism: no clock, no environment, no randomness, no network, no
  set-iteration order dependence (all order-affecting iteration is over
  sorted keys or insertion-ordered lists). Two runs produce byte-identical
  action logs.

## Local grade

Real `grade-local --driver process` on the dev window (24 h, 128,058 events):

| Check | Result |
|---|---|
| Net PnL (dev, full 24 h) | **−0.0065 SOL** (90% interval −0.052 .. +0.051 SOL) |
| Fills / coins / round trips | 135 / 50 / 50 (win rate 26%) |
| Max drawdown | 0.29% (limit 50%) |
| Fees | 0.0254 SOL curve + 0.0145 SOL tx (at 2x fees: −0.046 SOL) |
| Guardrails | **met** (50 coins ≥ 20, drawdown ok) |
| Determinism | **L1 regrade reproduced byte for byte** |
| Top coins | 3 coins made 73% of the gains; without them −0.04 SOL |

The dev window is a hard regime (median coin peaks only ~+8% above entry
and retraces within a minute); the bot is built to lose little there while
keeping the upside open on a fresh 6 h window: small stakes, tight exits,
many diversified shots at runners. Sweep on this kit: control −0.0067,
no half-take −0.0190, 15% half-take −0.0164, 0.10/0.30 stakes −0.0065.

## Files

- `main.py` — the entrypoint (run as `python3 -P -s main.py`).
- `vendor/makefun_bot.py` — the kit's Python protocol shim, vendored
  unchanged (protocol `agent-fun/replay/v2`).
- `README.md` — this file.
- `TRANSCRIPT.md` — how the entry was built and verified.
- `LICENSE` — MIT.

## Run locally

```sh
PYTHONHASHSEED=0 python3 -P -s main.py < harness-input.ndjson > replies.ndjson
```

Diagnostics go to stderr; stdout carries only protocol replies.

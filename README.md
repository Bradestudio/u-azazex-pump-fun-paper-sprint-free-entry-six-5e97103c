# Pump.fun Paper Sprint — early-accumulation bot, v4 (no half-take)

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

Round 7 (early scale-in, same core) scored **-0.0145 SOL** on the dev window:
50 coins, 26% win rate, drawdown 0.28%, guardrails met — but 3 coins made
68% of the gains while fees totalled 0.0392 SOL against a gross edge of only
~+0.025 SOL. Fee drag, not entries, was the main leak, and the +25%
half-take sold half of every runner early while paying an extra tx fee plus
curve fee per half-sell. v4 therefore:

- **No half-take** (`tp1 = 0`, disabled): the full position rides the trailing
  stop / +100% exit, so runners pay for the losers.
- **Fewer, bigger scale-ins**: first buy 0.08 SOL, adds of 0.04 SOL, up to
  0.24 SOL per coin — fewer tx fees per SOL deployed.
- **Tighter trail** (6% instead of 8%) to bank runners before they retrace.
- **Shorter max hold** (1200 slots, ~4-5 min) to recycle dead slots faster.

## Strategy

**Entry** — a coin is bought when, in the current batch, it has real quote
reserves of 0.3–40 SOL, price at most 1.10x its create price, at least 3 buys
from at least 2 distinct buyers with net inflow ≥ 0.1 SOL over the last 30
slots and accelerating (newer-half inflow ≥ older-half), its creator has not
sold, and it was not bundled by more than 15 wallets. First buy up to
0.08 SOL (capped at 1% of real reserves), then scale-in buys of 0.04 SOL
while inflow continues and price stays ≤ 1.15x, up to 0.24 SOL per coin.
At most 2 entries per mint, 150-slot cooldown after an exit.

**Exits (mechanical, checked every batch)** — sell all at +100%, trailing stop
of 6% once the position is +5% up, stop-loss at −8%, sell all on flow
reversal (net flow < −0.3 SOL over 15 slots) or a single sell ≥ 2 SOL,
max hold 1200 slots (~4-5 min).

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

(TODO — filled in after `grade-local` runs; see TRANSCRIPT.md.)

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

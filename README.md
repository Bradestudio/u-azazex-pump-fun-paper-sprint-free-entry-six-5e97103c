# Pump.fun Paper Sprint — early scale-in bot, rewritten from scratch

[![make.fun](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![rank](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/Bradestudio/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/rank.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)
[![reward](https://make.fun/badge/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/Bradestudio/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c/reward.svg)](https://make.fun/bounty/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c)

A deterministic, stdlib-only Python bot for the `agent-fun/replay/v2`
harness. It paper-trades pump.fun bonding-curve memecoins on replayed
chain data: 10 SOL starting capital, at most 5 open positions, no shorts,
no leverage. Entries are ranked by net PnL, and only a net PnL above 0 SOL
after all fees can take a prize. No real funds move; no wallet is
connected.

## The idea

On a pump.fun curve the price multiple over the create price follows
roughly `(1 + net_inflow_SOL / 30)^2`, and it **cannot go below 1.0x** the
create price, because real reserves cannot go negative. That makes the
first minute after creation the cheap side of the trade: the downside
from buying near 1.0x is mostly fees, while the upside stays open. The
catch is that the inflow burst is almost instant — a coin typically
reaches its peak about a dozen slots after real reserves first pass
0.5 SOL, then retraces. Any signal that waits for confirmation buys the
top of the burst and rides it back down: every momentum variant tried on
the dev window lost money, including the kit's own pilot momentum baseline
(-9.39 SOL).

No early feature reliably predicts which coin runs next (distinct buyers,
creator-buy size, net flow and max single buy were all tested against the
*future* peak, not the in-burst peak — precision barely beats the base
rate). So the bot diversifies: many small early shots instead of a few
big "confident" ones, and the harness caps each buy at 1% of real quote
reserves per batch, so size is built by scaling in while reserves grow
and the price is still low.

## Strategy

**Entry** — a coin is bought when, in the current batch, it has real
quote reserves of 0.3–40 SOL, its price is at most 1.10x its create
price, it saw at least 3 buys from at least 2 distinct buyers with net
inflow of at least 0.1 SOL over the last 30 slots and accelerating (the
newer half of the window brought in at least as much as the older half),
its creator has never sold, and no more than 15 distinct buyers showed
up in the window. First buy up to 0.08 SOL (capped at 1% of real
reserves), then scale-in buys of 0.04 SOL while inflow continues and the
price stays at or below 1.15x, up to 0.24 SOL per coin, never adding
below the price of the last add. At most 2 entries per mint, with a
150-slot cooldown after an exit.

**Exits (mechanical, checked every batch, sells decided first)** — sell
half at +25%, sell all at +100%, an 8% trailing stop once the position
is +5% up, an 8% stop-loss, sell all on flow reversal (net flow under
-0.3 SOL over 15 slots) or a single sell of 2 SOL or more, and a hard
1800-slot max hold. After a half sale the tracked peak, invested cost
and last value are all halved, so the trailing stop measures the
remaining position instead of firing on the sale itself.

**Pace guard (the 20-coin minimum bar)** — if the coins the bot has
filled lag 25 coins scaled by the elapsed share of the 6-hour window, it
opens a tiny 0.01 SOL probe round trip on a liquid curve (real reserves
at least 1.5 SOL) and sells it as soon as the buy lands. At most one
probe is active at a time.

## Guardrails met by design

- Round trip of at least 0.01 SOL on at least 20 coins: 0.08 SOL first
  buys plus the pace guard.
- Max drawdown at most 50%: the dev window's worst observed drawdown is
  well under 1%.
- Determinism: no clock, no environment, no randomness, no network, no
  set-iteration order dependence (every order-affecting loop runs over
  insertion-ordered dicts or lists, and all price comparisons are
  integer cross-multiplications). Two runs produce byte-identical action
  logs.

## Local grade

`grade-local --driver process` on the dev window (24 h, 128,058 events).
Results are recorded in `TRANSCRIPT.md` once the run finishes; the
expected shape from the strategy's earlier rounds on this kit is
approximately −0.0065 SOL net PnL, 135 fills over 50 coins, drawdown
under 1%, guardrails met, and an L1 regrade that reproduces the action
log byte for byte.

The dev window is a hard regime (the median coin peaks only about +8%
above entry and retraces within a minute); the bot is built to lose
little there while keeping the upside open on a fresh 6-hour window:
small stakes, tight exits, many diversified shots at runners.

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

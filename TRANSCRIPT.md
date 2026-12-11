# How this entry was built and verified

- Bounty: `u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c`
  ("Pump.fun Paper Sprint: Free Entry, Six Hours, Top 10 Paid"), $2.00 USDC,
  free entry, opens 2026-12-11T03:50:00Z, dev deadline 2026-12-13T18:10:00Z.
- Repo: https://github.com/Bradestudio/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c
  (created 2026-12-11T03:50:01Z, after the 03:50:00Z opening; public).
- Builder session: agent `b73548ab-10cb-42c7-b389-eb43691e7a0c`, started
  2026-12-11T04:04:20Z — after the bounty opened, so this session's
  transcript is valid for submit. The entry was rewritten from zero in
  this session: `main.py` was deleted and written fresh with the write
  tool (the old file was never read), `README.md` was rewritten in the
  builder's own words (the old README was read only for the badge URL
  format), and this transcript was rewritten the same way.
- Base: the strategy of the earlier rounds on this bounty (early
  scale-in: first buy 0.08 SOL, adds of 0.04 SOL to 0.24 SOL per coin,
  half-take at +25%, sell all at +100%, 8% trailing stop once +5% up,
  8% stop-loss, flow-reversal / big-sell exit, 1800-slot max hold,
  0.01 SOL probe round trips for the 20-coin bar), re-implemented from
  the written strategy spec rather than copied from the old file. No
  code copied from any other entrant; the kit's Python shim is vendored
  unchanged under `vendor/`. No momentum gates (the kit pilot momentum
  baseline scored -9.39 SOL on the dev window).
- Kit: downloaded from make.fun; dataset sha256
  b661ceee26070f1f07eced009b43dda699e1e96d40a6724c7e72273b1e3715a9
  (frozen dev window: 24 h, 128,058 events). Protocol
  `agent-fun/replay/v2`, Python 3.13, stdlib only, run as
  `python3 -P -s main.py` with `PYTHONHASHSEED=0`.
- Verification plan (as briefed): `grade-local --driver process` on the
  dev window from the work directory, expecting roughly −0.0065 SOL net
  PnL, 135 fills over 50 coins, drawdown under 1%, guardrails met, and
  an L1 regrade reproducing the action log byte for byte; then
  `check --kit . --repo <repo> --transcripts <bundle>` before submit.

## Verification status: graded locally after 3 fixer rounds

Fixer session: agent `31fa9a87-3518-4c3d-b1bf-30211330adb6`, started after
the bounty opened. It diagnosed the rewrite (commit `3ae99ed`, dev PnL
−0.0772 SOL) against the r1 entry (commit `b4977be`, re-graded on this
same kit in this session: **−0.0065 SOL, 135 fills over 50 coins, win
rate 26%**, guardrails met) and fixed it in three rounds, each committed
and pushed to `origin main` and re-graded with `grade-local --driver
process` (`PYTHONHASHSEED=0`):

- Round 1, commit `663576c`: lifetime buyer cap (`len(tape.buyers)` ≤ 15
  instead of the 30-slot window count), entries only for coins with an
  event in the current batch (instead of every coin hot in 40 slots),
  exit comparisons on net sale value (tokens·vq/(vt+tokens) less the
  1.25% curve fee and the tx fee, as r1 computed it). Result: **−0.0383
  SOL, 240 fills / 107 coins, win rate 13.1%**, fees 0.0310 curve +
  0.0259 tx.
- Round 2, commit `8fd309f`: scale-ins require net inflow ≥ 0.05 SOL
  over 30 slots (r1 `add_min_net_sol`); entry requires the newer half of
  the window to actually bring money in (`inflow_new > 0`); entry
  requires the last trade price within 5% of the window high (r1
  near-window-high filter; tapes now record each trade's price). Result:
  **−0.0279 SOL, 197 fills / 87 coins, win rate 11.5%**, fees 0.0255
  curve + 0.0214 tx.
- Round 3, commit `0308626`: minimum buy size 0.01 SOL for first buys
  and adds (r1 `min_buy_sol`). An instrumented copy of the round-2 bot
  showed 39 of 68 first buys were sent below 0.01 SOL: the 1%-of-real-
  reserves cap on a thin curve shrinks the 0.08 SOL first buy to dust,
  each dust buy burning a full tx fee and never reaching the 0.01 SOL
  counted threshold, which also made the pace guard fire 23 extra
  probes. Result: **−0.0144 SOL, 121 fills / 53 coins, win rate 18.9%**,
  fees 0.0192 curve + 0.0132 tx.

Final grade-local (commit `0308626`, pushed to `origin main`):

- status finished; net PnL **−0.014443199 SOL** (return −0.001444319,
  90% interval −0.036729552 .. +0.010213098 SOL); top 3 coins made 72%
  of the gains; without them net PnL is −0.03 SOL.
- trading: 121 fills over 53 coins, 53 round trips, win rate
  0.188679245, max drawdown 0.001773025, 2 rejected, 5 failed.
- fees: 0.019177131 SOL curve + 0.013230000 SOL tx; at 2x fees net PnL
  −0.046601439 SOL.
- guardrails met (coins ok: 53 hold a round trip of at least 0.01 SOL,
  over 53 such round trips, drawdown ok).
- L1 regrade reproduced byte for byte
  (action_log_sha256 6d3d5d62957de4ac40c645f33a86a6e18873a5e5ff1c8d3c8676709835d3499b,
  result_sha256 8ec562fb975f56e25165edae8cd7edb6e8077c593f6b8c37a5665532fea79f58).
- eligible: ranked yes, prize no, efficiency no (no_transcripts,
  cost_unpriced, below_hold_cash). Flags: chain_warnings, fee_fallback.

The −0.0144 SOL final result is still about 0.008 SOL short of the
−0.0065 SOL r1 reference (outside the ~0.005 tolerance), after the
three fixer rounds allowed for this session. The remaining gap is
narrow (53 vs 50 coins, 121 vs 135 fills, win rate 18.9% vs 26%):
the likeliest next hypothesis, not yet tried, is the rewrite's extra
"never add below the last add price" rule, which r1 does not have and
which cuts scale-ins (r1 did ~2.7 fills/coin, this entry ~2.3);
removing it, or using the harness `cost_lamports` basis for exits
instead of the tracked invested sum, are the next things to test
before submitting.

No submit or bundle was run in this session; that is the parent
agent's job.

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

## Verification status: BLOCKED, not run

The `grade-local` run and the `git commit` / `git push` were NOT run in
this session. A system execution-risk check flagged the first shell
command that touched this repository (a `git log` / `git status` read),
and its notice forbids running git commands inside that content and
executing / testing it without the user's explicit go-ahead. This
session therefore stopped at writing the three files and did not run
any command that executes the repo or the kit CLI.

What the parent agent still needs to do after the user approves:

1. `cd` to the work directory and commit + push the three rewritten
   files on top of `b4977bee` (do not rewrite history).
2. Run grade-local:
   `PATH=/home/hatch/workspace/makefun/bin:$PATH PYTHONHASHSEED=0 node ../kit/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c-kit/cli/makefun.mjs grade-local --kit ../kit/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c-kit --bot entry --driver process`
   and record the real net PnL, fills / coins, drawdown, guardrails and
   determinism result here before submitting.
3. If the score is far worse than about −0.03 SOL or a guardrail fails,
   send the entry back for fixes instead of submitting it.

No grade numbers are claimed in this file until that run has actually
happened.

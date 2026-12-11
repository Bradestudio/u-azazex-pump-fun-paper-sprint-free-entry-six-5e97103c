# How this entry was built and verified

- Bounty: `u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c`
  ("Pump.fun Paper Sprint: Free Entry, Six Hours, Top 10 Paid"), $2.00 USDC,
  free entry, opens 2026-12-11T03:50:00Z, dev deadline 2026-12-13T18:10:00Z.
- Base: our own round-7 entry (early scale-in bot, dev -0.0145 SOL), rewritten
  as v4 with the diagnosed revisions in `main.py`'s header and `README.md`:
  no half-take, fewer/bigger scale-ins (0.08 + 0.04s to 0.24 SOL), 6% trail,
  1200-slot max hold. No momentum gates (round 6 v3: -0.18 SOL; kit pilot
  momentum: -9.39 SOL). No code copied from any other entrant; the kit's
  Python shim is vendored unchanged under `vendor/`.
- Kit: downloaded from make.fun (kit.json + tarball), dataset sha256
  b661ceee26070f1f07eced009b43dda699e1e96d40a6724c7e72273b1e3715a9 (same frozen
  dev window as the previous pump.fun rounds).
- Repo: https://github.com/Bradestudio/u-azazex-pump-fun-paper-sprint-free-entry-six-5e97103c
  (created 2026-12-11T03:50:01Z, after the 03:50:00Z opening; public).
- Verification: `grade-local --driver process` on the dev window, then
  `check --kit . --repo <repo> --transcripts <bundle>` before submit.
  (Results recorded below once the runs finish.)

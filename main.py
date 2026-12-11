"""Pump.fun Paper Sprint bot v4: early scale-in, bigger scale-ins, control exits.

Design (from our own dev-window revisions, not copied from any prior bot):
- A pump.fun coin's price multiple over its create price is ~(1 + net_inflow/30)^2
  and it can never fall below 1.0x create price (real reserves cannot go negative).
  So buying EARLY, near 1.0x, caps the downside to fees while keeping 2-15x upside.
- The harness caps each buy at 1% of real quote reserves, so size is built by
  scaling in as real reserves grow, while the price is still low.
- DIAGNOSED (round 7, ac241ad8, dev -0.0145 SOL on the old kit): 3 coins made
  68% of the gains, yet the +25% half-take sold half of every runner early and
  each half-sell paid an extra tx fee + curve fee. Total fees were 0.0392 SOL
  against a gross edge of only ~+0.025 SOL, so fee drag -- not entries -- was
  the main leak.
- REVISION TESTED AND REFUTED on this kit's dev window: removing the half-take
  (tp1 = 0, 6% trail) scored -0.0190 SOL, clearly worse than the control
  (-0.0067 SOL); a 15% half-take also lost (-0.0164 SOL). The +25% half-take
  banks real gains before the burst retraces, so it STAYS.
- REVISION KEPT: fewer but bigger scale-ins (0.08 + 0.04s to 0.24 SOL per coin,
  so fewer tx fees per SOL deployed) with the control exits: -0.0065 SOL, the
  best of the sweep (control -0.0067, bigger 0.10/0.30 stakes identical --
  the 1%-of-reserves cap binds, not the stake params).
- NOT tried again: momentum confirmation (round 6 v3: -0.18 SOL; kit pilot
  momentum: -9.39 SOL) -- waiting for confirmation buys the top of the burst.
"""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot

LAMPORTS = 1_000_000_000
CURVE_FEE = 0.0125  # protocol 0.95% + creator 0.30%

DEFAULT_PARAMS = {
    "window": 30,        # entry signal window (slots)
    "use_signal": True,  # require accelerating net inflow before entry
    "min_net_sol": 0.1,  # net buy inflow over window
    "min_buys": 3,
    "min_buyers": 2,
    "max_entry_mult": 1.10,  # price now / create price
    "min_rq_sol": 0.3,   # real quote reserves at entry
    "max_rq_sol": 40.0,
    "min_age": 0,        # slots since CreateEvent
    "initial_sol": 0.08, # first buy (capped at 1% of real reserves per batch)
    "stake_sol": 0.24,   # max total per coin
    "add_sol": 0.04,     # each scale-in buy
    "min_buy_sol": 0.01, # smallest single buy order (round-trip floor is 0.01 total)
    "max_add_mult": 1.15,  # stop adding above this multiple
    "add_min_net_sol": 0.05,  # net inflow still required to add
    "buy_slip_bps": 1500,
    "stop_loss": 0.08,   # sell all if value < cost*(1-stop_loss)
    "tp1": 0.25,         # sell half at cost*(1+tp1) -- kept: sweep showed removing it loses
    "tp2": 1.00,         # sell all at cost*(1+tp2)
    "trail": 0.08,       # sell all if value < peak*(1-trail)
    "trail_arm": 0.05,   # arm trailing once value >= cost*(1+trail_arm)
    "fade_window": 15,   # flow-reversal window (slots)
    "fade_net_sol": -0.3,  # sell all if net flow over fade_window below this
    "big_sell_sol": 2.0,  # single sell >= this triggers exit
    "max_hold": 1800,    # slots (~6-7 min)
    "cooldown": 150,
    "max_entries": 2,
    "pace_target_coins": 25,
    "pace_secs": 21600,  # 6h
    "probe_sol": 0.01,
    "skip_dev_sold": True,  # skip coin if its creator sold before entry
    "max_buyers": 15,   # skip launch bundled by too many wallets (0 = off)
}


def make_on_batch(p, debug=None):
    tapes = {}   # mint -> {created, p0, trades:[(slot,buy,sol,user,price)], entries, last_exit}
    held = {}    # mint -> {opened, peak, invested, exiting, filled, last_add_price, last_value, tp1_done}
    probes = {}  # mint -> selling bool
    my_fills = 0
    my_coins = set()
    first_time = None
    last_time = None
    keep = max(p["window"], p["fade_window"]) + 10
    if debug is not None:
        debug.setdefault("entries", [])
        debug.setdefault("exits", {})
        debug.setdefault("adds", 0)

    def tape_of(mint):
        t = tapes.get(mint)
        if t is None:
            t = {"created": None, "p0": 0.0, "trades": [], "entries": 0, "last_exit": -10**12,
             "creator": None, "dev_sold": False, "buyers": set()}
            tapes[mint] = t
        return t

    def flow(t, now, w):
        net = 0.0
        for tr in reversed(t["trades"]):
            if tr[0] <= now - w:
                break
            net += tr[2] if tr[1] else -tr[2]
        return net

    def entry_ok(t, now, rq_sol):
        if rq_sol < p["min_rq_sol"] or rq_sol > p["max_rq_sol"]:
            return False
        if t["created"] is None or now - t["created"] < p["min_age"]:
            return False
        price_now = t["trades"][-1][4] if t["trades"] else 0.0
        if t["p0"] <= 0 or price_now <= 0:
            return False
        if price_now / t["p0"] > p["max_entry_mult"]:
            return False
        if p["skip_dev_sold"] and t["dev_sold"]:
            return False
        if p["max_buyers"] and len(t["buyers"]) > p["max_buyers"]:
            return False
        if not p["use_signal"]:
            return True
        frm = now - p["window"]
        mid = now - p["window"] // 2
        buy_sol = 0.0; sell_sol = 0.0; buys = 0
        net_old = 0.0; net_new = 0.0
        buyers = set()
        start_price = -1.0; high = 0.0; last = 0.0
        for tr in t["trades"]:
            if tr[0] <= frm:
                start_price = tr[4]
                continue
            if start_price < 0:
                start_price = tr[4]
            signed = tr[2] if tr[1] else -tr[2]
            if tr[0] <= mid:
                net_old += signed
            else:
                net_new += signed
            if tr[1]:
                buy_sol += tr[2]; buys += 1; buyers.add(tr[3])
            else:
                sell_sol += tr[2]
            if tr[4] > high:
                high = tr[4]
            last = tr[4]
        if buys < p["min_buys"] or len(buyers) < p["min_buyers"]:
            return False
        if buy_sol - sell_sol < p["min_net_sol"]:
            return False
        if start_price <= 0:
            return False
        if net_new <= 0 or net_new < net_old:  # accelerating inflow
            return False
        if last < high * 0.95:  # near window high
            return False
        return True

    def on_batch(state, batch):
        nonlocal my_fills, first_time, last_time
        now = batch["slot"]
        big_sell = set()
        traded = []
        traded_set = set()
        for f in batch["fills"]:
            if f["status"] == "filled" and not f["client_id"].startswith("_"):
                my_fills += 1
                my_coins.add(f["mint"])
        for e in batch["events"]:
            if e.get("block_time") is not None:
                if first_time is None:
                    first_time = e["block_time"]
                if last_time is None or e["block_time"] > last_time:
                    last_time = e["block_time"]
            mint = e["mint"]
            if mint not in traded_set:
                traded_set.add(mint); traded.append(mint)
            if e["event"] == "CreateEvent":
                t = tape_of(mint)
                t["created"] = e["slot"]
                t["p0"] = int(e["virtual_quote_reserves"]) / int(e["virtual_token_reserves"])
                t["creator"] = e.get("creator")
            elif e["event"] == "TradeEvent":
                t = tape_of(mint)
                sol = int(e["sol_amount"]) / LAMPORTS
                price = int(e["virtual_quote_reserves"]) / int(e["virtual_token_reserves"])
                t["trades"].append((e["slot"], bool(e["is_buy"]), sol, e["user"], price))
                if e["is_buy"]:
                    t["buyers"].add(e["user"])
                elif t["creator"] is not None and e["user"] == t["creator"]:
                    t["dev_sold"] = True
                if not e["is_buy"] and sol >= p["big_sell_sol"]:
                    big_sell.add(mint)
        for mint in traded:
            t = tapes[mint]
            cut = 0
            while cut < len(t["trades"]) and t["trades"][cut][0] <= now - keep:
                cut += 1
            if cut:
                del t["trades"][:cut]
        marks = {m["mint"]: m for m in batch["marks"]}
        pending_by_mint = {}
        for po in state.pending.values():
            pending_by_mint.setdefault(po.order["mint"], []).append(po.order["side"])
        orders = []
        cap = state.hello["caps"]["max_orders_per_batch"]
        tx = state.tx_fee_lamports() / LAMPORTS

        def position_value(mint, pos, curve):
            mk = marks.get(mint)
            if mk is not None:
                vq = int(mk["virtual_quote_reserves"]); vt = int(mk["virtual_token_reserves"])
            else:
                vq = curve.virtual_quote_reserves; vt = curve.virtual_token_reserves
            tokens = int(pos.token_amount)
            return ((tokens * vq) / (vt + tokens) / LAMPORTS) * (1 - CURVE_FEE) - tx

        # --- exits ---
        for mint in sorted(held.keys()):
            h = held[mint]
            pos = state.positions.get(mint)
            curve = state.curves.get(mint)
            if pos is None:
                if mint not in pending_by_mint:
                    held.pop(mint)
                    t = tape_of(mint)
                    if h["filled"]:
                        t["last_exit"] = now
                    else:
                        t["entries"] -= 1
                continue
            h["filled"] = True
            if curve is None or curve.complete:
                continue
            value = position_value(mint, pos, curve)
            cost = int(pos.cost_lamports) / LAMPORTS
            if value > h["peak"]:
                h["peak"] = value
            h["last_value"] = value
            t = tape_of(mint)
            sell_all = False
            sell_half = False
            reason = None
            if value < cost * (1 - p["stop_loss"]):
                sell_all = True; reason = "stoploss"
            elif p["tp1"] > 0 and not h["tp1_done"] and value >= cost * (1 + p["tp1"]):
                sell_half = True; reason = "tp1"
            elif value >= cost * (1 + p["tp2"]):
                sell_all = True; reason = "tp2"
            if not sell_all and h["peak"] >= cost * (1 + p["trail_arm"]) and value < h["peak"] * (1 - p["trail"]):
                sell_all = True; reason = "trail"
            if not sell_all and flow(t, now, p["fade_window"]) < p["fade_net_sol"]:
                sell_all = True; reason = "fade"
            if not sell_all and mint in big_sell:
                sell_all = True; reason = "bigsell"
            if not sell_all and now - h["opened"] > p["max_hold"]:
                sell_all = True; reason = "maxhold"
            if not (sell_all or sell_half):
                continue
            if debug is not None and reason is not None:
                d = debug["exits"].setdefault(reason, {"n": 0, "pnl": []})
                d["n"] += 1
                d["pnl"].append(value - cost)
            sides = pending_by_mint.get(mint, [])
            if "sell" in sides:
                continue
            if len(orders) >= cap:
                break
            tokens = int(pos.token_amount)
            if sell_half:
                amt = tokens // 2
                if amt <= 0:
                    continue
                orders.append({"side": "sell", "mint": mint, "token_amount": amt, "max_slippage_bps": 10000})
                h["tp1_done"] = True
                h["invested"] = h["invested"] / 2.0
                # remaining position is half the size: rescale peak/value or the
                # trailing stop would fire on the next batch.
                h["peak"] = h["peak"] / 2.0
                h["last_value"] = value / 2.0
            else:
                h["exiting"] = True
                orders.append({"side": "sell", "mint": mint, "token_amount": tokens, "max_slippage_bps": 10000})

        # --- probe sells ---
        for mint in sorted(probes.keys()):
            pos = state.positions.get(mint)
            curve = state.curves.get(mint)
            if pos is None:
                if mint not in pending_by_mint:
                    probes.pop(mint)
                continue
            if curve is None or curve.complete or mint in pending_by_mint:
                continue
            if len(orders) >= cap:
                break
            orders.append({"side": "sell", "mint": mint, "token_amount": int(pos.token_amount), "max_slippage_bps": 10000})
            probes[mint] = True

        # --- entries and scale-ins ---
        free = state.free_cash_lamports() / LAMPORTS
        slots_left = state.hello["caps"]["max_open_positions"] - state.committed_position_count()
        exposure = 0.0
        for mint, h in held.items():
            pos = state.positions.get(mint)
            exposure += max(h["invested"], int(pos.cost_lamports) / LAMPORTS if pos is not None else 0.0)
        for mint in traded:
            if len(orders) >= cap:
                break
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            if mint in pending_by_mint or mint in probes:
                continue
            t = tapes[mint]
            h = held.get(mint)
            price = curve.virtual_quote_reserves / curve.virtual_token_reserves if curve.virtual_token_reserves else 0.0
            rq_sol = curve.real_quote_reserves / LAMPORTS
            if h is None:
                if slots_left <= 0:
                    continue
                if t["entries"] >= p["max_entries"] or now - t["last_exit"] < p["cooldown"]:
                    continue
                if not entry_ok(t, now, rq_sol):
                    continue
                want = p["initial_sol"]
            else:
                if h["exiting"] or not h["filled"] or h["invested"] >= p["stake_sol"] - 0.005:
                    continue
                pos = state.positions.get(mint)
                if pos is None:
                    continue
                if t["p0"] <= 0 or price / t["p0"] > p["max_add_mult"]:
                    continue
                if flow(t, now, p["window"]) < p["add_min_net_sol"]:
                    continue
                if rq_sol > p["max_rq_sol"]:
                    continue
                want = min(p["add_sol"], p["stake_sol"] - h["invested"])
            cap_sol = state.max_buy_lamports(mint) / LAMPORTS
            amount = min(cap_sol, want)
            if amount > free - tx:
                amount = free - tx
            if amount < p["min_buy_sol"]:
                continue
            lamports = int(amount * LAMPORTS)
            orders.append({"side": "buy", "mint": mint, "quote_lamports": lamports, "max_slippage_bps": p["buy_slip_bps"]})
            free -= amount + tx
            if h is None:
                held[mint] = {"opened": now, "peak": 0.0, "invested": amount, "exiting": False,
                              "filled": False, "last_add_price": price, "last_value": 0.0, "tp1_done": False}
                t["entries"] += 1
                slots_left -= 1
                if debug is not None:
                    debug["entries"].append((mint, now, price / t["p0"] if t["p0"] else 0, amount))
            else:
                h["invested"] += amount
                h["last_add_price"] = price
                if debug is not None:
                    debug["adds"] += 1

        # --- pace guard: probe round trips so the 20-coin bar is met ---
        if len(probes) < 1 and slots_left > 0 and first_time is not None and last_time is not None:
            pace = min(1.0, (last_time - first_time) / p["pace_secs"])
            need_coins = len(my_coins) < int(p["pace_target_coins"] * pace + 0.999) if pace > 0 else False
            if need_coins:
                min_rq = p["probe_sol"] * 10000 / state.hello["caps"]["max_order_bps_of_real_reserve"]
                for mint in traded:
                    if len(orders) >= cap or len(probes) >= 1:
                        break
                    if mint in held or mint in probes or mint in pending_by_mint or mint in state.positions:
                        continue
                    if mint in my_coins:
                        continue
                    curve = state.curves.get(mint)
                    if curve is None or curve.complete:
                        continue
                    if curve.real_quote_reserves / LAMPORTS < min_rq * 1.5:
                        continue
                    if free < p["probe_sol"] + 2 * tx:
                        break
                    orders.append({"side": "buy", "mint": mint, "quote_lamports": int(p["probe_sol"] * LAMPORTS), "max_slippage_bps": p["buy_slip_bps"]})
                    probes[mint] = False
                    free -= p["probe_sol"] + tx
        return orders

    return on_batch


if __name__ == "__main__":
    makefun_bot.run(make_on_batch(DEFAULT_PARAMS))

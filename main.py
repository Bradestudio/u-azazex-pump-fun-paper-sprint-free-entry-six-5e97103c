"""Pump.fun Paper Sprint: an early scale-in bot.

The idea this bot is built on: on a pump.fun curve the price multiple over
the create price tracks ``(1 + net_inflow_SOL / 30) ** 2``, and it cannot
print below the create price at all, because real reserves cannot go
negative. The cheap side of a coin is therefore the first minute after it
is created, while fresh money is still flowing in and the price is still
near 1.0x. This bot buys small and early into accelerating inflow, adds
while the inflow keeps coming and the price stays low, and exits on fixed
mechanical rules instead of holding and hoping.

Entry (checked on every batch, only for coins with an event in this
batch): real quote reserves 0.3-40 SOL, current price at most 1.10x the
create price, at least 3 buys from at least 2 distinct buyers with net
inflow of at least 0.1 SOL over the last 30 slots and accelerating (the
newer half of the window brought in at least as much as the older half
and actually brought money in), the last trade price still within 5% of
the window high, the creator has never sold, and no more than 15 distinct
buyers over the coin's lifetime. First buy 0.08 SOL (capped at 1% of real
reserves per batch by the harness), then scale-in buys of 0.04 SOL while
net inflow over the last 30 slots stays at or above 0.05 SOL and the
price stays at or below 1.15x, up to 0.24 SOL per coin, never adding below
the price of the last add. No buy smaller than 0.01 SOL is ever sent: on a
thin curve the 1%-of-reserves cap would otherwise produce dust buys that
burn a full tx fee and never count toward the pace guard. At most 2 entries
per mint, with a 150-slot cooldown after an exit. Buy slippage 1500 bps.

Exits (checked every batch, sells first so a position never sits through a
batch unprotected): all exit comparisons use the NET sale value -- what a
sell actually returns after the 1.25% curve fee and the tx fee. Sell half
at +25% (net value >= cost * 1.25), sell all at +100%, an 8% trailing stop
once the position is +5% up, an 8% stop-loss, sell all on flow reversal
(net flow under -0.3 SOL over the last 15 slots) or a single sell of 2 SOL
or more, and a hard 1800-slot max hold. Sell slippage 10000 bps. After a
half sale the tracked peak, invested cost and last value are all halved, so
the trailing stop measures the remaining position instead of firing on the
sale itself.

Pace guard (the 20-coin minimum bar): if the coins the bot has filled lag
25 coins scaled by the elapsed share of the 6-hour window, it opens a tiny
0.01 SOL probe round trip on a liquid curve (real reserves at least 1.5
SOL) and sells it as soon as the buy lands. At most one probe is active.

Bookkeeping: one tape per coin (create slot, create price, creator, a flag
for creator sells, the recent trades, the buyers, how many entries were
taken, the last exit slot, and how much was bought). Tapes are trimmed to
trades newer than 310 slots. One position record per held coin (opened
slot, peak value, invested cost, whether a sell is in flight, whether a
buy has filled, the price of the last add, the last value, whether the
+25% half-take fired, and whether it is a probe). Pending orders are read
from the shim every batch so a mint never gets a doubled buy or sell.

Determinism: no clock, no environment, no randomness, no network. Every
loop that can affect the order of orders runs over insertion-ordered dicts
or lists; sets of strings are never iterated. All price comparisons are
integer cross-multiplications, never floats. Two runs therefore produce
byte-identical action logs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402  (after the sys.path line: -P leaves the script directory off sys.path)

LAMPORTS_PER_SOL = makefun_bot.LAMPORTS_PER_SOL

# --- sizing (lamports) ---
FIRST_BUY = 80_000_000            # 0.08 SOL
ADD_BUY = 40_000_000              # 0.04 SOL
MAX_INVESTED_PER_COIN = 240_000_000  # 0.24 SOL
PROBE_BUY = 10_000_000            # 0.01 SOL
MIN_BUY = 10_000_000              # 0.01 SOL; r1 min_buy_sol -- never send a
                                  # buy smaller than this (a 1%-of-reserves
                                  # cap on a thin curve would otherwise send
                                  # dust buys that burn a full tx fee and never
                                  # count toward the pace guard)
BUY_SLIPPAGE_BPS = 1500
SELL_SLIPPAGE_BPS = 10000

# --- entry filters ---
RESERVE_MIN = 300_000_000         # 0.3 SOL of real quote reserves
RESERVE_MAX = 40_000_000_000      # 40 SOL
PROBE_RESERVE_MIN = 1_500_000_000  # 1.5 SOL
ENTRY_WINDOW = 30                 # slots of inflow history
ENTRY_HALF = 15                   # slots per half of the window
ENTRY_MIN_BUYS = 3
ENTRY_MIN_BUYERS = 2
ENTRY_MAX_BUYERS = 15
ENTRY_MIN_INFLOW = 100_000_000    # 0.1 SOL net inflow
ADD_MIN_INFLOW = 50_000_000      # 0.05 SOL net inflow over ENTRY_WINDOW to scale in
MAX_ENTRIES_PER_MINT = 2
EXIT_COOLDOWN = 150               # slots after an exit before re-entry

# --- exits ---
MAX_HOLD = 1800                   # slots
FLOW_WINDOW = 15                  # slots for the reversal check
FLOW_REVERSAL = 300_000_000       # -0.3 SOL net flow over FLOW_WINDOW
BIG_SELL = 2_000_000_000          # 2 SOL in one sell
CURVE_FEE_NUM = 9875              # keep 98.75% after the 1.25% curve fee
CURVE_FEE_DEN = 10000

# --- tape and pace ---
TAPE_KEEP = 310                   # max(ENTRY_WINDOW, 300) + 10 slots
HOT_WINDOW = 40                   # slots; only coins traded this recently are scanned
PACE_TARGET_COINS = 25
SIX_HOUR_SLOTS = 54000            # 6 h at ~0.4 s per slot


class Tape:
    """What the bot remembers about one coin."""

    __slots__ = (
        "created_slot",
        "p0_num",
        "p0_den",
        "creator",
        "dev_sold",
        "trades",
        "buyers",
        "entries",
        "last_exit",
        "bought",
    )

    def __init__(self):
        self.created_slot = None
        #: Create price as a ratio (virtual quote / virtual token reserves).
        self.p0_num = 0
        self.p0_den = 0
        self.creator = None
        #: True once any sell by the creator has been seen.
        self.dev_sold = False
        #: Recent trades: (slot, is_buy, sol_lamports, user), slot ordered.
        self.trades = []
        #: Every buyer ever seen, insertion ordered; only len() and membership used.
        self.buyers = {}
        self.entries = 0
        #: Slot of the last full exit, or None.
        self.last_exit = None
        #: Lamports of buy fills on this mint.
        self.bought = 0


class Position:
    """What the bot remembers about one held coin."""

    __slots__ = (
        "opened",
        "peak",
        "invested",
        "exiting",
        "filled",
        "last_add_num",
        "last_add_den",
        "last_value",
        "tp1_done",
        "probe",
    )

    def __init__(self):
        self.opened = 0
        #: Highest value (lamports) the remaining position has reached.
        self.peak = 0
        #: Lamports spent on buys for the remaining position.
        self.invested = 0
        #: A sell order for this mint is in flight.
        self.exiting = False
        #: At least one buy fill has landed.
        self.filled = False
        #: Price at the last buy fill, as (virtual quote, virtual token).
        self.last_add_num = 0
        self.last_add_den = 0
        self.last_value = 0
        #: The +25% half-take has fired.
        self.tp1_done = False
        #: A pace-guard probe: sell it all as soon as the buy lands.
        self.probe = False


class Book:
    """All of the bot's memory, in insertion order throughout."""

    def __init__(self):
        self.tapes = {}       # mint -> Tape, first-seen order
        self.positions = {}   # mint -> Position
        self.intents = {}     # client_id -> (kind, mint) for orders sent
        self.hot = {}         # mint -> slot of its latest trade
        self.liquid = {}      # mint -> True, real reserves >= PROBE_RESERVE_MIN
        self.counted = {}     # mint -> True, buy fills >= 0.01 SOL
        self.probe_mint = None
        self.first_slot = None


BOOK = Book()


def current_price(state, mint):
    """(virtual quote, virtual token) reserves of a curve, or (0, 0)."""
    curve = state.curves.get(mint)
    if curve is None:
        return (0, 0)
    return (curve.virtual_quote_reserves, curve.virtual_token_reserves)


def window_stats(tape, slot):
    """Flow over the last ENTRY_WINDOW slots.

    Returns (buys, distinct buyers, net inflow, newer-half net inflow,
    older-half net inflow, a sell of at least BIG_SELL in the last
    FLOW_WINDOW slots was seen, last trade price (num, den), highest
    trade price in the window (num, den)). All amounts in lamports.
    """
    lo = slot - ENTRY_WINDOW
    mid = slot - ENTRY_HALF
    flow_lo = slot - FLOW_WINDOW
    buys = 0
    buyers = {}
    inflow = 0
    inflow_new = 0
    inflow_old = 0
    big_sell = False
    last_num = 0
    last_den = 0
    high_num = 0
    high_den = 0
    for (ts, is_buy, sol, user, p_num, p_den) in tape.trades:
        if ts <= lo:
            continue
        if p_den > 0 and (high_den == 0 or p_num * high_den > high_num * p_den):
            high_num = p_num
            high_den = p_den
        last_num = p_num
        last_den = p_den
        if is_buy:
            buys += 1
            buyers[user] = True
            inflow += sol
            if ts > mid:
                inflow_new += sol
            else:
                inflow_old += sol
        else:
            inflow -= sol
            if ts > mid:
                inflow_new -= sol
            else:
                inflow_old -= sol
            if ts > flow_lo and sol >= BIG_SELL:
                big_sell = True
    return buys, len(buyers), inflow, inflow_new, inflow_old, big_sell, last_num, last_den, high_num, high_den


def apply_events(book, state, batch):
    """Fold the batch's events into the tapes."""
    slot = state.slot
    for e in batch["events"]:
        kind = e.get("event")
        mint = e.get("mint")
        if not isinstance(mint, str):
            continue
        if kind == "CreateEvent":
            tape = book.tapes.get(mint)
            if tape is None:
                tape = Tape()
                book.tapes[mint] = tape
            tape.created_slot = int(e.get("slot", slot))
            tape.p0_num = int(e.get("virtual_quote_reserves", "0") or "0")
            tape.p0_den = int(e.get("virtual_token_reserves", "0") or "0")
            creator = e.get("creator")
            if isinstance(creator, str):
                tape.creator = creator
        elif kind == "TradeEvent":
            tape = book.tapes.get(mint)
            if tape is None:
                tape = Tape()
                book.tapes[mint] = tape
            ts = int(e.get("slot", slot))
            is_buy = bool(e.get("is_buy"))
            sol = int(e.get("sol_amount", "0") or "0")
            user = e.get("user")
            if not isinstance(user, str):
                user = ""
            creator = e.get("creator")
            if isinstance(creator, str) and tape.creator is None:
                tape.creator = creator
            tape.trades.append(
                (
                    ts,
                    is_buy,
                    sol,
                    user,
                    int(e.get("virtual_quote_reserves", "0") or "0"),
                    int(e.get("virtual_token_reserves", "0") or "0"),
                )
            )
            if is_buy and user:
                tape.buyers[user] = True
            if not is_buy and user and tape.creator is not None and user == tape.creator:
                tape.dev_sold = True
            book.hot[mint] = ts
            curve = state.curves.get(mint)
            if curve is not None and curve.real_quote_reserves >= PROBE_RESERVE_MIN:
                book.liquid[mint] = True
            keep_from = ts - TAPE_KEEP
            trades = tape.trades
            cut = 0
            while cut < len(trades) and trades[cut][0] <= keep_from:
                cut += 1
            if cut:
                del trades[:cut]
        elif kind == "CompleteEvent":
            book.liquid.pop(mint, None)


def apply_fills(book, state, batch):
    """Fold the batch's fills into positions, tapes and the probe."""
    for f in batch["fills"]:
        cid = f.get("client_id")
        mint = f.get("mint")
        side = f.get("side")
        status = f.get("status")
        intent = book.intents.pop(cid, None) if isinstance(cid, str) else None
        if not isinstance(mint, str):
            continue
        if status != "filled":
            if side == "sell":
                pos = book.positions.get(mint)
                if pos is not None:
                    pos.exiting = False
            if intent is not None and intent[0] == "buy_probe" and book.probe_mint == mint:
                book.probe_mint = None
            continue
        quote = int(f.get("quote_lamports", "0") or "0")
        fill_slot = int(f.get("slot", state.slot))
        if side == "buy":
            tape = book.tapes.get(mint)
            if tape is None:
                tape = Tape()
                book.tapes[mint] = tape
            tape.bought += quote
            if tape.bought >= PROBE_BUY:
                book.counted[mint] = True
            pos = book.positions.get(mint)
            if pos is None:
                pos = Position()
                pos.opened = fill_slot
                pos.invested = quote
                pos.filled = True
                pos.last_add_num, pos.last_add_den = current_price(state, mint)
                pos.probe = bool(intent is not None and intent[0] == "buy_probe")
                book.positions[mint] = pos
                tape.entries += 1
            else:
                pos.invested += quote
                pos.filled = True
                pos.last_add_num, pos.last_add_den = current_price(state, mint)
        else:
            pos = book.positions.get(mint)
            if intent is not None and intent[0] == "sell_half":
                if pos is not None:
                    # The remaining position is half the size: halve the
                    # cost basis, the peak and the last value with it.
                    pos.invested //= 2
                    pos.peak //= 2
                    pos.last_value //= 2
                    pos.tp1_done = True
                    pos.exiting = False
            else:
                if pos is not None:
                    del book.positions[mint]
                tape = book.tapes.get(mint)
                if tape is not None:
                    tape.last_exit = fill_slot
                if book.probe_mint == mint:
                    book.probe_mint = None


def pending_by_side(state):
    """(mints with a buy in flight, mints with a sell in flight)."""
    buys = {}
    sells = {}
    for p in state.pending.values():
        if p.order["side"] == "buy":
            buys[p.order["mint"]] = True
        else:
            sells[p.order["mint"]] = True
    return buys, sells


def cleanup(book, state, pending_buy, pending_sell):
    """Drop position records the account no longer holds; clear stale flags."""
    for mint in list(book.positions):
        if mint not in state.positions and mint not in pending_buy and mint not in pending_sell:
            del book.positions[mint]
    for mint, pos in book.positions.items():
        if pos.exiting and mint not in pending_sell:
            pos.exiting = False


def decide_exits(book, state, orders, pending_sell, free, tx):
    """Mechanical exits, checked for every held coin, every batch."""
    slot = state.slot
    cap = state.hello["caps"]["max_orders_per_batch"]
    for mint in list(book.positions):
        if len(orders) >= cap:
            break
        pos = book.positions[mint]
        holding = state.positions.get(mint)
        if holding is None or holding.token_amount <= 0:
            continue
        if pos.exiting or mint in pending_sell:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete or curve.virtual_token_reserves <= 0:
            continue
        tokens = holding.token_amount
        # Net sale value: what a sell actually returns -- tokens sold
        # against the curve (vt + tokens in the denominator), less the
        # 1.25% curve fee and the tx fee. Gross value overstates every
        # exit trigger and lets losers run past their stops.
        value = tokens * curve.virtual_quote_reserves // (curve.virtual_token_reserves + tokens)
        value = value * CURVE_FEE_NUM // CURVE_FEE_DEN - tx
        if value > pos.peak:
            pos.peak = value
        pos.last_value = value
        invested = pos.invested
        if invested <= 0:
            continue
        action = None
        if pos.probe and pos.filled:
            action = "all"
        elif value >= 2 * invested:
            action = "all"
        elif not pos.tp1_done and value * 4 >= invested * 5:
            action = "half"
        elif pos.peak * 20 >= invested * 21 and value * 100 < pos.peak * 92:
            action = "all"
        elif value * 100 < invested * 92:
            action = "all"
        else:
            tape = book.tapes.get(mint)
            if tape is not None:
                _b, _n, _inf, inflow_new, _o, big_sell, _ln, _ld, _hn, _hd = window_stats(tape, slot)
                if inflow_new < -FLOW_REVERSAL or big_sell:
                    action = "all"
            if action is None and slot - pos.opened >= MAX_HOLD:
                action = "all"
        if action is None or free < tx:
            continue
        if action == "half":
            amount = tokens // 2
            if amount <= 0:
                continue
            kind = "sell_half"
        else:
            amount = tokens
            kind = "sell_probe" if pos.probe else "sell_all"
        cid = state.client_id()
        orders.append(
            {
                "side": "sell",
                "client_id": cid,
                "mint": mint,
                "token_amount": amount,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            }
        )
        book.intents[cid] = (kind, mint)
        pos.exiting = True
        free -= tx
    return free


def decide_entries(book, state, orders, pending_buy, free, tx, traded):
    """First buys and scale-ins, only for coins with an event in this batch."""
    slot = state.slot
    caps = state.hello["caps"]
    max_positions = caps["max_open_positions"]
    committed = state.committed_position_count()
    new_slots = 0
    for mint in traded:
        if len(orders) >= caps["max_orders_per_batch"]:
            break
        if mint in pending_buy:
            continue
        tape = book.tapes.get(mint)
        curve = state.curves.get(mint)
        if tape is None or curve is None or curve.complete:
            continue
        pos = book.positions.get(mint)
        if pos is not None and pos.exiting:
            continue
        if tape.p0_num <= 0 or tape.p0_den <= 0 or tape.dev_sold:
            continue
        vq = curve.virtual_quote_reserves
        vt = curve.virtual_token_reserves
        if vt <= 0:
            continue
        buys, buyers, inflow, inflow_new, inflow_old, _big, last_num, last_den, high_num, high_den = window_stats(tape, slot)
        # Lifetime buyer cap: the tape accumulates every buyer since
        # create; a window-only count lets a bundled launch keep
        # qualifying batch after batch as early buyers age out.
        if len(tape.buyers) > ENTRY_MAX_BUYERS:
            continue
        if buys < ENTRY_MIN_BUYS or buyers < ENTRY_MIN_BUYERS:
            continue
        # Accelerating inflow, and the newer half must actually bring
        # money in (not just be less negative than the older half).
        if inflow < ENTRY_MIN_INFLOW or inflow_new <= 0 or inflow_new < inflow_old:
            continue
        if pos is None:
            if tape.entries >= MAX_ENTRIES_PER_MINT:
                continue
            if tape.last_exit is not None and slot - tape.last_exit < EXIT_COOLDOWN:
                continue
            real = curve.real_quote_reserves
            if real < RESERVE_MIN or real > RESERVE_MAX:
                continue
            if vq * tape.p0_den * 10 > vt * tape.p0_num * 11:
                continue
            # Near the window high: do not buy a coin whose price already
            # retraced more than 5% from its burst high in the window
            # (last/high >= 19/20, compared by cross-multiplication).
            if (
                last_den <= 0
                or high_den <= 0
                or last_num * high_den * 20 < high_num * last_den * 19
            ):
                continue
            if committed + new_slots >= max_positions:
                continue
            amount = min(FIRST_BUY, state.max_buy_lamports(mint))
            if amount <= 0 or free < amount + tx:
                continue
            kind = "buy_first"
        else:
            if pos.invested >= MAX_INVESTED_PER_COIN:
                continue
            # Scale in only while fresh money is still flowing in.
            if inflow < ADD_MIN_INFLOW:
                continue
            if vq * tape.p0_den * 20 > vt * tape.p0_num * 23:
                continue
            if pos.last_add_den > 0 and vq * pos.last_add_den < vt * pos.last_add_num:
                continue
            amount = min(
                ADD_BUY,
                MAX_INVESTED_PER_COIN - pos.invested,
                state.max_buy_lamports(mint),
            )
            if amount <= 0 or free < amount + tx:
                continue
            kind = "buy_add"
        # Never send a dust buy: below 0.01 SOL the tx fee alone eats the
        # position, and the fill never counts toward the pace guard.
        if amount < MIN_BUY:
            continue
        cid = state.client_id()
        orders.append(
            {
                "side": "buy",
                "client_id": cid,
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            }
        )
        book.intents[cid] = (kind, mint)
        free -= amount + tx
        if pos is None:
            new_slots += 1
    return free


def decide_probe(book, state, orders, pending_buy, pending_sell, free, tx):
    """One tiny probe round trip when the filled-coin count lags the pace."""
    if book.probe_mint is not None or book.first_slot is None:
        return free
    caps = state.hello["caps"]
    if len(orders) >= caps["max_orders_per_batch"]:
        return free
    elapsed = state.slot - book.first_slot
    if elapsed < 0:
        elapsed = 0
    if elapsed > SIX_HOUR_SLOTS:
        elapsed = SIX_HOUR_SLOTS
    target = PACE_TARGET_COINS * elapsed // SIX_HOUR_SLOTS
    if len(book.counted) >= target:
        return free
    if state.committed_position_count() >= caps["max_open_positions"]:
        return free
    if free < PROBE_BUY + tx:
        return free
    for mint in list(book.liquid):
        curve = state.curves.get(mint)
        if (
            curve is None
            or curve.complete
            or curve.real_quote_reserves < PROBE_RESERVE_MIN
            or mint in book.positions
            or mint in pending_buy
            or mint in pending_sell
            or mint in book.counted
        ):
            del book.liquid[mint]
            continue
        tape = book.tapes.get(mint)
        if tape is not None and tape.entries >= MAX_ENTRIES_PER_MINT:
            del book.liquid[mint]
            continue
        amount = min(PROBE_BUY, state.max_buy_lamports(mint))
        if amount < PROBE_BUY:
            del book.liquid[mint]
            continue
        cid = state.client_id()
        orders.append(
            {
                "side": "buy",
                "client_id": cid,
                "mint": mint,
                "quote_lamports": amount,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            }
        )
        book.intents[cid] = ("buy_probe", mint)
        book.probe_mint = mint
        return free - amount - tx
    return free


def on_batch(state, batch):
    if BOOK.first_slot is None:
        BOOK.first_slot = state.slot
    apply_events(BOOK, state, batch)
    apply_fills(BOOK, state, batch)
    pending_buy, pending_sell = pending_by_side(state)
    cleanup(BOOK, state, pending_buy, pending_sell)
    orders = []
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    free = decide_exits(BOOK, state, orders, pending_sell, free, tx)
    # Only coins with an event in this batch are considered for entries
    # or scale-ins; scanning every recently-hot coin re-enters coins
    # whose burst already passed.
    traded = []
    traded_seen = {}
    for e in batch["events"]:
        mint = e.get("mint")
        if isinstance(mint, str) and mint not in traded_seen:
            traded_seen[mint] = True
            traded.append(mint)
    free = decide_entries(BOOK, state, orders, pending_buy, free, tx, traded)
    free = decide_probe(BOOK, state, orders, pending_buy, pending_sell, free, tx)
    return orders


def on_done(state, done):
    print(
        "done: cash=%d lamports positions=%d counted_coins=%d"
        % (state.cash, len(state.positions), len(BOOK.counted)),
        file=sys.stderr,
    )


if __name__ == "__main__":
    makefun_bot.run(on_batch, on_done=on_done)

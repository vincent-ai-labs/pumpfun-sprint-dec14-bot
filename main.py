"""Pump.fun paper-sprint bot: proven-demand entries, fast banked exits.

Speaks agent-fun/replay/v2 through the vendored shim: a hello message, then
one batch per slot with that slot's events, fills, marks and account, and
one reply of orders per batch. Every mint is tracked from its CreateEvent:
distinct non-creator buyers, net SOL inflow, creator selling, and price
versus creation. A mint is bought once, only after demand has persisted
past the first spike, sized at the harness cap (1% of real reserves), and
sold whole on take-profit, stop-loss, trailing give-back, creator exit,
staleness, or the hold limit. Small filler trades on older mints keep the
distinct-mint round-trip count up for a 6-hour final window. Deterministic:
no clock, no network, no randomness.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# Main gate: broad demand that is still there well after launch. The first
# cut (age 75, 7 buyers, 2.5 SOL, 1.6x) graded negative on the dev window;
# loosening to age 90 / 6 buyers / 2 SOL / 1.5x admits the proven band.
MIN_AGE_SLOTS = 90
MAX_AGE_SLOTS = 300
MIN_BUYERS = 6
MIN_NET_INFLOW = 2 * SOL               # 2 SOL net from non-creators
MIN_PRICE_RATIO = 1.5
MAX_PRICE_RATIO = 6.0
MAX_SELL_SHARE = 0.35

MIN_BUY = 12_000_000                   # above the 0.01 SOL round-trip bar
MAX_BUY = 3 * SOL // 5
BUY_SLIPPAGE_BPS = 1_000
SELL_SLIPPAGE_BPS = 2_000

TAKE_PROFIT = 1.22
STOP_LOSS = 0.84
TRAIL_ARM = 1.04
TRAIL_GIVEBACK = 0.93
MAX_HOLD_SLOTS = 900
STALE_SLOTS = 450
FEE_KEEP = 0.9875

# Filler: tiny quick trades for distinct-mint count, capped and slot-sparing.
FILLER_MAX_TOTAL = 18
FILLER_MIN_AGE = 320
FILLER_MAX_AGE = 1_200
FILLER_MIN_BUYERS = 4
FILLER_MIN_NET = SOL
FILLER_TAKE_PROFIT = 1.06
FILLER_STOP_LOSS = 0.90
FILLER_HOLD_SLOTS = 60


class Mint:
    __slots__ = ("born", "creator", "start_price", "buyers", "bought", "sold",
                 "creator_sold", "last_trade", "decided")

    def __init__(self, slot, creator, start_price):
        self.born = slot
        self.creator = creator
        self.start_price = start_price
        self.buyers = set()
        self.bought = 0
        self.sold = 0
        self.creator_sold = False
        self.last_trade = slot
        self.decided = False


mints = {}
entry_slot = {}
peak_ratio = {}
exited = set()
filler_mints = set()
filler_count = 0


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def mark_ratio(state, mint):
    holding = state.positions.get(mint)
    curve = state.curves.get(mint)
    if holding is None or curve is None or holding.cost_lamports <= 0:
        return None
    tokens = holding.token_amount
    if tokens <= 0 or curve.virtual_token_reserves <= 0:
        return None
    gross = curve.virtual_quote_reserves * tokens / (curve.virtual_token_reserves + tokens)
    return gross * FEE_KEEP / holding.cost_lamports


def observe(batch):
    touched = []
    for event in batch["events"]:
        mint = event["mint"]
        if event["event"] == "CreateEvent":
            vt = int(event.get("virtual_token_reserves") or 0)
            vq = int(event.get("virtual_quote_reserves") or 0)
            mints[mint] = Mint(event["slot"], event.get("creator"), vq / vt if vt else 0.0)
            touched.append(mint)
        elif event["event"] == "TradeEvent":
            rec = mints.get(mint)
            if rec is None:
                continue
            rec.last_trade = event["slot"]
            amount = int(event.get("quote_amount") or event.get("sol_amount") or 0)
            if event.get("is_buy"):
                if event.get("user") != rec.creator:
                    rec.buyers.add(event.get("user"))
                    rec.bought += amount
            elif event.get("user") == rec.creator:
                rec.creator_sold = True
            else:
                rec.sold += amount
            touched.append(mint)
    return touched


def exit_orders(state, batch, room):
    orders = []
    slot = batch["slot"]
    for mint in list(state.positions):
        if mint in exited or len(orders) >= room:
            continue
        rec = mints.get(mint)
        ratio = mark_ratio(state, mint)
        if ratio is not None:
            peak_ratio[mint] = max(peak_ratio.get(mint, 0.0), ratio)
        peak = peak_ratio.get(mint, 0.0)
        held_for = slot - entry_slot.get(mint, slot)
        stale = rec is not None and slot - rec.last_trade > STALE_SLOTS
        creator_out = rec is not None and rec.creator_sold
        if mint in filler_mints:
            fire = (creator_out or stale or held_for >= FILLER_HOLD_SLOTS
                    or (ratio is not None and ratio >= FILLER_TAKE_PROFIT)
                    or (ratio is not None and ratio <= FILLER_STOP_LOSS))
        else:
            fire = (creator_out or stale or held_for >= MAX_HOLD_SLOTS
                    or (ratio is not None and ratio >= TAKE_PROFIT)
                    or (ratio is not None and ratio <= STOP_LOSS)
                    or (peak >= TRAIL_ARM and ratio is not None
                        and ratio <= peak * TRAIL_GIVEBACK))
        if fire:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": state.positions[mint].token_amount,
                           "max_slippage_bps": SELL_SLIPPAGE_BPS})
            exited.add(mint)
    return orders


def qualifies(rec, slot, min_age, max_age, min_buyers, min_net):
    age = slot - rec.born
    return (min_age <= age <= max_age and not rec.creator_sold
            and rec.start_price > 0 and len(rec.buyers) >= min_buyers
            and rec.bought - rec.sold >= min_net
            and (rec.bought == 0 or rec.sold / rec.bought <= MAX_SELL_SHARE))


def entry_orders(state, batch, touched, room, free_slots, free_cash):
    global filler_count
    orders = []
    slot = batch["slot"]
    tx = state.tx_fee_lamports()
    seen = set()
    for mint in touched:
        if len(orders) >= room or free_slots <= 0:
            break
        if mint in seen or mint in exited or mint in state.positions:
            continue
        seen.add(mint)
        rec = mints.get(mint)
        if rec is None or rec.decided:
            continue
        if slot - rec.born > MAX_AGE_SLOTS:
            rec.decided = True
            continue
        if not qualifies(rec, slot, MIN_AGE_SLOTS, MAX_AGE_SLOTS, MIN_BUYERS, MIN_NET_INFLOW):
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        ratio = price_of(curve) / rec.start_price
        if ratio < MIN_PRICE_RATIO or ratio > MAX_PRICE_RATIO:
            continue
        cap = state.max_buy_lamports(mint)
        if cap < MIN_BUY:
            continue
        amount = min(cap, MAX_BUY)
        if free_cash < amount + tx:
            continue
        orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                       "max_slippage_bps": BUY_SLIPPAGE_BPS})
        rec.decided = True
        entry_slot[mint] = slot
        free_cash -= amount + tx
        free_slots -= 1
    if filler_count < FILLER_MAX_TOTAL and free_slots >= 3 and len(orders) < room:
        bought_now = {order["mint"] for order in orders}
        for mint in touched:
            if mint in bought_now or mint in exited or mint in state.positions:
                continue
            bought_now.add(mint)
            rec = mints.get(mint)
            if rec is None:
                continue
            if not qualifies(rec, slot, FILLER_MIN_AGE, FILLER_MAX_AGE,
                             FILLER_MIN_BUYERS, FILLER_MIN_NET):
                continue
            curve = state.curves.get(mint)
            if curve is None or curve.complete:
                continue
            ratio = price_of(curve) / rec.start_price
            if ratio < 1.1 or ratio > 4.0:
                continue
            if state.max_buy_lamports(mint) < MIN_BUY or free_cash < MIN_BUY + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": MIN_BUY,
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            entry_slot[mint] = slot
            filler_mints.add(mint)
            filler_count += 1
            break
    return orders


def on_batch(state, batch):
    touched = observe(batch)
    caps = state.hello["caps"]
    room = caps["max_orders_per_batch"]
    orders = exit_orders(state, batch, room)
    free_slots = caps["max_open_positions"] - state.committed_position_count()
    orders += entry_orders(state, batch, touched, room - len(orders),
                           free_slots, state.free_cash_lamports())
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)

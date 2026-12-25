"""Momentum-breakout paper bot for the Pump.fun 6H replay sprint (Dec 24).

Deliberately unlike a small-stake mean-reversion bot: only the top 10 of a
large field are paid and ranking is raw net_pnl, so this entry trades
variance for rank. It concentrates in a few confirmed breakouts and lets
winners run instead of clipping them at a modest take-profit.

Strategy (deterministic: no clock, no randomness, no network):
- Entry, once per mint, only on a confirmed breakout: at least 30 trades,
  age at most 1,200 slots, trade velocity at least 1 trade / 40 slots of
  age, and spot price between 1.4x and 5x its first-seen price (momentum
  proven, not yet exhausted). Candidates in a batch are ranked by breakout
  multiple (capped) times velocity, best first, not first-come.
- Sizing scales with the venue size cap: stake is the full
  max_buy_lamports clipped to [0.03, 0.08] SOL, at most 8 concurrent
  positions. Thin curves that cannot absorb 0.03 SOL are skipped.
- Exits: hard stop -25%; dead-money exit after 600 slots if still under
  +10%; scale out half at +80% and let the rest run; after a +50% peak a
  fall back to +5% exits (breakeven guard); after a +80% peak a 25%
  trailing stop applies; full exit at +300% or after 1,800 slots.
  The harness flattens anything left at the end.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

MIN_STAKE = 30_000_000       # 0.03 SOL floor: skip curves too thin to matter
MAX_STAKE = 80_000_000       # 0.08 SOL ceiling per coin
MAX_CONCURRENT = 8
MIN_TRADES = 30
MAX_AGE_SLOTS = 1_200
SLOTS_PER_TRADE = 40         # velocity: trades * 40 >= age
BREAKOUT_MIN_PCT = 140       # price >= 1.40x first seen
BREAKOUT_MAX_PCT = 500       # price <= 5.00x first seen

STOP_LOSS = 0.75
DEAD_SLOTS = 600
DEAD_RATIO = 1.10
SCALE_OUT_RATIO = 1.80       # sell half here
FULL_TAKE_RATIO = 4.00       # +300%: take it all
BREAKEVEN_ARM = 1.50
BREAKEVEN_FLOOR = 1.05
TRAIL_ARM = 1.80
TRAIL_DROP = 0.75
MAX_HOLD_SLOTS = 1_800
BUY_SLIPPAGE_BPS = 800       # momentum entries move fast; pay for the fill
SELL_SLIPPAGE_BPS = 1_500    # exits matter more than price on a dump

first_price = {}   # mint -> (virtual_quote, virtual_token, slot) first seen
bought = set()     # mints ever bought (never rebuy)
entry_slot = {}    # mint -> slot its position was first seen held
peak_ratio = {}    # mint -> best price/cost ratio seen while held
scaled_out = set()  # mints that already sold their first half


def _pending_sell(state, mint):
    return any(p.order["side"] == "sell" and p.order["mint"] == mint
               for p in state.pending.values())


def _sell(orders, caps, mint, amount):
    if amount > 0 and len(orders) < caps["max_orders_per_batch"]:
        orders.append({"side": "sell", "mint": mint,
                       "token_amount": amount,
                       "max_slippage_bps": SELL_SLIPPAGE_BPS})
        return True
    return False


def on_batch(state, batch):
    caps = state.hello["caps"]
    slot = state.slot
    orders = []

    for e in batch["events"]:
        mint = e["mint"]
        if mint not in first_price:
            curve = state.curves.get(mint)
            if curve is not None and curve.virtual_token_reserves > 0 \
                    and curve.virtual_quote_reserves > 0:
                born = curve.created_slot if curve.created_slot is not None else slot
                first_price[mint] = (curve.virtual_quote_reserves,
                                     curve.virtual_token_reserves, born)

    # Exits first, so freed cash/positions can be reused in a later batch.
    for mint, holding in list(state.positions.items()):
        if holding.token_amount <= 0 or holding.cost_lamports <= 0:
            continue
        entry_slot.setdefault(mint, slot)
        curve = state.curves.get(mint)
        if curve is None or curve.complete or curve.virtual_token_reserves <= 0:
            continue
        ratio = (curve.virtual_quote_reserves * holding.token_amount) / (
            curve.virtual_token_reserves * holding.cost_lamports)
        peak = peak_ratio[mint] = max(peak_ratio.get(mint, ratio), ratio)
        held = slot - entry_slot[mint]
        if _pending_sell(state, mint):
            continue
        if (ratio <= STOP_LOSS or ratio >= FULL_TAKE_RATIO
                or held >= MAX_HOLD_SLOTS
                or (held >= DEAD_SLOTS and ratio < DEAD_RATIO)
                or (peak >= BREAKEVEN_ARM and ratio <= BREAKEVEN_FLOOR)
                or (peak >= TRAIL_ARM and ratio <= peak * TRAIL_DROP)):
            _sell(orders, caps, mint, holding.token_amount)
        elif ratio >= SCALE_OUT_RATIO and mint not in scaled_out:
            if _sell(orders, caps, mint, holding.token_amount // 2):
                scaled_out.add(mint)

    # Rank this batch's breakout candidates; buy the strongest first.
    room = min(caps["max_open_positions"], MAX_CONCURRENT) \
        - state.committed_position_count()
    free = state.free_cash_lamports()
    tx = state.tx_fee_lamports()
    candidates = []
    seen = set()
    for e in batch["events"]:
        mint = e["mint"]
        if mint in seen or mint in bought or mint in state.positions \
                or mint not in first_price:
            continue
        seen.add(mint)
        curve = state.curves.get(mint)
        if curve is None or curve.complete or curve.trades < MIN_TRADES:
            continue
        fq, ft, born = first_price[mint]
        age = slot - born
        if age < 0 or age > MAX_AGE_SLOTS or curve.virtual_token_reserves <= 0:
            continue
        if curve.trades * SLOTS_PER_TRADE < age:
            continue
        # Breakout band vs first seen, cross-multiplied to stay in integers:
        # BREAKOUT_MIN_PCT/100 <= (vq/vt)/(fq/ft) <= BREAKOUT_MAX_PCT/100
        lhs = curve.virtual_quote_reserves * ft * 100
        base = fq * curve.virtual_token_reserves
        if base <= 0:
            continue
        if lhs < base * BREAKOUT_MIN_PCT or lhs > base * BREAKOUT_MAX_PCT:
            continue
        cap = state.max_buy_lamports(mint)
        if cap < MIN_STAKE:
            continue
        stake = min(cap, MAX_STAKE)
        # Score: breakout multiple (capped at 3x) weighted by trade velocity.
        multiple = min(lhs / base, 300.0)
        velocity = curve.trades / max(age, 1)
        candidates.append((-multiple * velocity, mint, stake))

    candidates.sort()
    for _score, mint, stake in candidates:
        if room <= 0 or len(orders) >= caps["max_orders_per_batch"]:
            break
        if free < stake + tx:
            continue
        orders.append({"side": "buy", "mint": mint,
                       "quote_lamports": stake,
                       "max_slippage_bps": BUY_SLIPPAGE_BPS})
        bought.add(mint)
        free -= stake + tx
        room -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)

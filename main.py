"""Regime-switch hourly Solana strategy for agent-fun/bars-replay/v1.

Design (72h final window, long-only, 25% max weight, ~15bps/side costs):
- Bar 0: equal-weight the whole universe, like buy-and-hold, so the first
  move is captured instead of waited out; 7 fills also seed the trade count.
- Rebalance every 12 bars from bar 12, lookback min(24, history):
  * Breadth strong (>=6 of 7 with positive lookback return): offence.
    Hold the top 4 by volatility-adjusted momentum (return / hourly vol),
    equal weight at the 25% cap, so a rising tape is held concentrated in
    its strongest, steadiest names rather than diluted equally.
  * Breadth weak: defence. Hold up to 4 laggards that are still above
    water on the lookback (smallest positive return first, not in a
    3-bar freefall). Least-extended names that have not broken trend;
    if none qualify, hold cash. Fewer than 4 qualifiers means partial
    cash, which is the drawdown guard in a falling tape.
- Between rebalances: a position worth <=93% of cost is sold (hard stop);
  if equity falls 12% from its peak, everything is sold and the bot waits
  for the next rebalance (well inside the 25% drawdown guardrail).
- Fee discipline: no-trade band of 1.5% of equity per name, slippage cap
  150bps, and buys are skipped when modelled pool impact exceeds 40bps.
Deterministic: pure arithmetic on bar closes, sorted tie-breaks, no clock,
no randomness, no network.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars  # noqa: E402

REBALANCE_EVERY = 12
FIRST_REBALANCE = 12
LOOKBACK = 24
TOP_K = 4
BREADTH_STRONG = 6
STOP_RATIO = 0.93
PEAK_DD_STOP = 0.12
NO_TRADE_BAND = 0.015  # fraction of equity
MAX_SLIPPAGE_BPS = 150
MAX_IMPACT_BPS = 40

closes = {}          # symbol -> [close, ...] in arrival order
orders_sent = 0
peak_equity = None
halted_until_rebalance = False


def _returns(series, n):
    out = []
    for i in range(max(1, len(series) - n), len(series)):
        if series[i - 1] > 0:
            out.append(math.log(series[i] / series[i - 1]))
    return out


def _vol(series, n=24):
    r = _returns(series, n)
    if len(r) < 2:
        return 0.01
    mean = sum(r) / len(r)
    var = sum((x - mean) ** 2 for x in r) / len(r)
    return max(math.sqrt(var), 0.0005)


def _mom(series, look):
    if len(series) <= look or series[-1 - look] <= 0:
        return None
    return series[-1] / series[-1 - look] - 1.0


def target_weights(state, rel):
    """Dict symbol -> target fraction of equity, or None for no rebalance."""
    symbols = [s["symbol"] for s in state.hello["symbols"]]
    look = min(LOOKBACK, rel)
    mom = {}
    for sym in symbols:
        m = _mom(closes.get(sym, []), look)
        if m is not None:
            mom[sym] = m
    if len(mom) < 4:
        return None
    breadth = sum(1 for m in mom.values() if m > 0)
    if breadth >= BREADTH_STRONG:
        scored = sorted(
            (s for s in mom if mom[s] > 0),
            key=lambda s: (-(mom[s] / _vol(closes[s])), s),
        )
        chosen = scored[:TOP_K]
    else:
        def not_freefall(sym):
            m3 = _mom(closes[sym], 3)
            return m3 is None or m3 > -0.02

        chosen = [s for s in sorted(mom, key=lambda s: (mom[s], s))
                  if mom[s] > 0 and not_freefall(s)][:TOP_K]
    if not chosen:
        return {}
    cap = state.hello["caps"]["max_weight_bps"] / 10000.0
    weight = min(cap, 1.0 / len(chosen))
    return {s: weight for s in chosen}


def orders_to_target(state, targets):
    """Sells first, then buys, honouring cash, weight cap and the band."""
    global orders_sent
    equity = state.equity
    band = int(equity * NO_TRADE_BAND)
    min_notional = int(state.hello["fees"]["min_notional_quote_units"])
    sells, buys = [], []
    for sym in sorted(set(targets) | set(state.positions)):
        held = state.positions.get(sym)
        held_value = state.value(sym, held.qty) if held else 0
        target_value = int(equity * targets.get(sym, 0.0))
        diff = target_value - held_value
        if held and target_value == 0:
            sells.append({"side": "sell", "symbol": sym, "qty": held.qty,
                          "max_slippage_bps": MAX_SLIPPAGE_BPS})
        elif held and diff < -band:
            # partial sell: qty proportional to the excess value
            qty = held.qty * (-diff) // max(held_value, 1)
            if qty > 0:
                sells.append({"side": "sell", "symbol": sym, "qty": qty,
                              "max_slippage_bps": MAX_SLIPPAGE_BPS})
        elif diff > band:
            buys.append((sym, diff))
    cash = state.cash
    buy_orders = []
    for sym, diff in buys:
        spend = min(diff, cash, state.weight_room(sym))
        if spend < min_notional:
            continue
        impact = state.impact_bps(sym, spend)
        if impact is not None and impact > MAX_IMPACT_BPS:
            continue
        buy_orders.append({"side": "buy", "symbol": sym,
                           "notional_quote_units": spend,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
        cash -= spend
    orders = (sells + buy_orders)[: state.hello["caps"]["max_orders_per_bar"]]
    orders_sent += len(orders)
    return orders


def on_batch(state, batch):
    global peak_equity, halted_until_rebalance
    for bar in batch["bars"]:
        closes.setdefault(bar["symbol"], []).append(float(bar["c"]))
    if state.warming_up:
        return []
    rel = state.seq - state.warmup_bars
    peak_equity = state.equity if peak_equity is None else max(peak_equity, state.equity)

    symbols = [s["symbol"] for s in state.hello["symbols"] if state.close(s["symbol"]) is not None]
    if rel == 0 and symbols and not state.positions:
        n = min(len(symbols), state.hello["caps"]["max_open_positions"],
                state.hello["caps"]["max_orders_per_bar"])
        cap_value = state.hello["caps"]["max_weight_bps"] * state.equity // 10000
        slice_value = min(state.cash // n, cap_value)
        if slice_value < int(state.hello["fees"]["min_notional_quote_units"]):
            return []
        orders = [{"side": "buy", "symbol": s, "notional_quote_units": slice_value,
                   "max_slippage_bps": MAX_SLIPPAGE_BPS} for s in symbols[:n]]
        globals()["orders_sent"] += len(orders)
        return orders

    is_rebalance = rel >= FIRST_REBALANCE and (rel - FIRST_REBALANCE) % REBALANCE_EVERY == 0
    if is_rebalance:
        halted_until_rebalance = False
        targets = target_weights(state, rel)
        if targets is not None:
            return orders_to_target(state, targets)
        return []

    if halted_until_rebalance:
        return []
    # Portfolio peak-drawdown guard.
    if peak_equity and state.equity < peak_equity * (1 - PEAK_DD_STOP) and state.positions:
        halted_until_rebalance = True
        return orders_to_target(state, {})
    # Per-position hard stop.
    stops = {}
    for sym, held in state.positions.items():
        if held.cost > 0 and state.value(sym, held.qty) <= held.cost * STOP_RATIO:
            stops[sym] = held
    if stops:
        orders = [{"side": "sell", "symbol": s, "qty": stops[s].qty,
                   "max_slippage_bps": MAX_SLIPPAGE_BPS} for s in sorted(stops)]
        orders = orders[: state.hello["caps"]["max_orders_per_bar"]]
        globals()["orders_sent"] += len(orders)
        return orders
    return []


if __name__ == "__main__":
    makefun_bars.run(on_batch)

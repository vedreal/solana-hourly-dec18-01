# Notes

## Scoring context

72h forward hourly window after the deadline, long-only, 25% max weight,
10bps fee + 5bps slippage per side plus pool impact, at least 8 trades,
max drawdown 25%, must beat equal-weight buy-and-hold to be paid.

## Research on the kit dev window (136 hourly bars, all 7 assets down)

Approximate close-to-close backtest over all 65 rolling 72h windows
(15bps/side costs): buy-and-hold averaged -$242 per $10,000. Pure
cross-sectional momentum and 6h rebalancing both lost to buy-and-hold
(fees and whipsaw); waiting in cash for a first signal also lost in
rising windows. What helped: (1) starting equal-weight immediately,
(2) rotating only every 12h, (3) holding cash when few names had a
positive trailing return, and (4) in weak breadth holding the
least-extended still-positive names rather than the strongest.

## Exact-fill local simulation

A local harness simulator (orders fill at next bar open with fee,
slippage and constant-product impact from `o_depth`, flatten at the
final close) ran the shipped `main.py` as a subprocess over the dev
bars, 72h windows starting every 4 bars (17 windows):

- Strategy: mean PnL -$229, median -$138, ~20 trades/window,
  worst max drawdown 11.0%.
- Buy-and-hold, same windows: mean -$272, median -$397.
- Full 136-bar dev window: strategy -$641 vs buy-and-hold -$869,
  28 trades, max drawdown 6.5%.

The dev window is a single downtrend regime, so parameters were kept
round and principled (12h rebalance, 24h lookback, breadth 6/7 for
offence) rather than grid-fitted; the breadth-6 variant was the only
change adopted from variant testing (breadth 4/5, no stop, raw-momentum
ranking, 6h rebalance and a 24h first rebalance were all worse or equal).

## Determinism

No clock, environment, randomness or network reads; sorted symbol
tie-breaks everywhere; float arithmetic only on bar closes.

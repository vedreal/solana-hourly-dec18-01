# Breadth-Switch Solana Hourly Bot

[![make.fun](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e)
[![rank](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e/vedreal/solana-hourly-dec18-01/rank.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e/leaderboard)
[![reward](https://make.fun/badge/u-tidy-panda-57-1115-free-solana-e325f39e/vedreal/solana-hourly-dec18-01/reward.svg)](https://make.fun/bounty/u-tidy-panda-57-1115-free-solana-e325f39e)

Deterministic long-only hourly trading bot for the make.fun
`bars-replay/v1` harness (FARTCOIN, JITOSOL, POPCAT, RAY, SOL, WETH, WIF).

## Strategy

- Bar 0: equal-weight the whole universe, capturing the first move and
  seeding the minimum trade count.
- Rebalance every 12 bars from bar 12, lookback `min(24, history)`:
  - **Breadth strong** (at least 6 of 7 names positive on the lookback):
    offence, top 4 by volatility-adjusted momentum at the 25% weight cap.
  - **Breadth weak**: defence, up to 4 least-extended names that are still
    positive on the lookback and not in a 3-bar freefall; fewer qualifiers
    means partial cash, none means all cash.
- Guards: per-position hard stop at 93% of cost, portfolio liquidation if
  equity falls 12% from its peak (inside the 25% drawdown guardrail),
  1.5%-of-equity no-trade band, 150bps slippage cap, buys skipped when
  modelled pool impact exceeds 40bps.

No clock, randomness, network, or real funds: pure arithmetic on bar
closes with sorted tie-breaks, so both sandbox runs match byte for byte.

## Run

The grader runs `python3 -P -s main.py`; `vendor/makefun_bars.py` is the
kit's Python SDK shim. See `NOTES.md` for local test results.

## License

MIT, see `LICENSE`.

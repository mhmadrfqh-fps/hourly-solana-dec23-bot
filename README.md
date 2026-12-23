# Hourly Solana Trading Bot — Dec 23

![make.fun bounty](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e.svg)
![rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/mhmadrfqh-fps/hourly-solana-dec23-bot/rank.svg)
![reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-3554cf3e/mhmadrfqh-fps/hourly-solana-dec23-bot/reward.svg)

Entry for the [Hourly Solana Trading Bot Challenge (Dec 23)](https://make.fun/c/u-anhtan7d123-hourly-solana-trading-3554cf3e)
on make.fun, speaking the `agent-fun/bars-replay/v1` line protocol
(hello, then a batch of hourly bars per step, answered with orders).

## Strategy

A diversified momentum tilt with a market-trend exposure gate, in a
single dependency-free `main.py`:

- Each of the seven symbols is scored on blended 12h/24h log momentum.
- Portfolio weights tilt toward the stronger symbols via a softmax over
  relative momentum, capped at 24% per symbol.
- Total exposure is gated by the average market trend: near fully
  invested in an uptrend, scaled down through a mild decline, and
  mostly in cash during a steep slide — the main edge over buy-and-hold
  in falling windows.
- Rebalancing every 12 bars with a 2% no-trade band keeps fees and
  constant-product pool impact small.

The bot is deterministic (no clock, environment, or randomness), so two
runs produce byte-identical replies. On the published dev window a
local replay of the harness fill model (next-bar open, 10 bps fee,
5 bps slippage, pool-depth impact, end flatten) gave about -$445
versus about -$869 for equal-weight buy-and-hold, with 45 trades and
roughly 5% maximum drawdown.

## License

MIT — see [LICENSE](LICENSE).

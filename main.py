#!/usr/bin/env python3
"""Hourly Solana bars bot for the agent-fun/bars-replay/v1 protocol.

The harness sends one hello line, then a batch of hourly bar data per
step; this bot answers every batch with a reply holding its orders.
Strategy: a diversified momentum tilt whose total exposure is gated by
the market-wide trend. Each symbol is scored on blended 12h/24h log
momentum, weights tilt toward the stronger symbols (capped per symbol),
and gross exposure scales down when the average trend is negative so a
falling market is mostly sat out in cash instead of ridden down.
Rebalancing happens every 6 bars with a no-trade band, which keeps fees
and pool impact small relative to the hourly moves being harvested.
Deterministic: no clock, no environment, no randomness.
"""

import json
import math
import sys

REBALANCE_EVERY = 12       # bars between portfolio rebalances
FAST_HOURS = 12            # fast momentum lookback, in bars
SLOW_HOURS = 24            # slow momentum lookback, in bars
TILT = 0.5                 # softmax sharpness on relative momentum
MAX_WEIGHT = 0.24          # per-symbol cap, under the 25% house cap
FULL_GROSS = 0.98          # exposure when the market trend is positive
BAND = 0.02                # ignore weight changes smaller than this
SLIPPAGE_BPS = 250         # generous bound; impact on these pools is tiny


class Bot:
    def __init__(self, hello):
        self.symbols = [s["symbol"] for s in hello["symbols"]]
        self.meta = {s["symbol"]: s for s in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}          # symbol -> qty (integer units)
        self.closes = {s: [] for s in self.symbols}   # close history per symbol
        self.latest_close = {}
        self.seq = -1
        self.counter = 0

    def _value(self, symbol, qty):
        """Position value in quote units at the latest close."""
        price = self.latest_close.get(symbol)
        if price is None or qty == 0:
            return 0
        meta = self.meta[symbol]
        scale = 10 ** (meta["qty_scale"] + meta["price_scale"] - self.quote_scale)
        return qty * price // scale

    def _momentum(self, symbol):
        """Blended log momentum; 0 until a few bars of history exist."""
        hist = self.closes[symbol]
        n = len(hist) - 1
        if n < 3:
            return 0.0
        fast = min(FAST_HOURS, n)
        slow = min(SLOW_HOURS, n)
        return (0.65 * math.log(hist[-1] / hist[-1 - fast])
                + 0.35 * math.log(hist[-1] / hist[-1 - slow]))

    def _target_weights(self):
        """Desired portfolio weights for this rebalance."""
        scores = {s: self._momentum(s) for s in self.symbols}
        market = sum(scores.values()) / len(scores)
        # Exposure gate: full size in an uptrend, scaled down as the
        # average trend turns negative, near cash in a steep slide.
        if market >= 0:
            gross = FULL_GROSS
        elif market >= -0.01:
            gross = FULL_GROSS * 0.6
        elif market >= -0.025:
            gross = FULL_GROSS * 0.35
        else:
            gross = FULL_GROSS * 0.15
        raw = {s: math.exp(TILT * (scores[s] - market) * 10.0)
               for s in self.symbols}
        total = sum(raw.values())
        weights = {s: gross * raw[s] / total for s in self.symbols}
        # Enforce the per-symbol cap, spilling excess to the rest.
        for _ in range(len(self.symbols)):
            over = [s for s in self.symbols if weights[s] > MAX_WEIGHT]
            if not over:
                break
            excess = sum(weights[s] - MAX_WEIGHT for s in over)
            for s in over:
                weights[s] = MAX_WEIGHT
            rest = [s for s in self.symbols if s not in over]
            rest_total = sum(weights[s] for s in rest)
            for s in rest:
                share = weights[s] / rest_total if rest_total else 1.0 / len(rest)
                weights[s] += excess * share
        return weights

    def _orders_for(self, weights):
        """Buy/sell orders moving current holdings toward the targets.

        Sells are emitted first; buys are sized against cash on hand
        only, since sell proceeds cannot fund buys in the same reply.
        """
        orders = []
        cash_left = self.cash
        for symbol in self.symbols:
            qty = self.positions.get(symbol, 0)
            have = self._value(symbol, qty)
            want = int(weights.get(symbol, 0.0) * self.equity)
            if have - want > BAND * self.equity and qty > 0:
                sell_qty = qty if want <= 0 else qty * (have - want) // have
                if sell_qty > 0:
                    orders.append(self._order("sell", symbol, qty=sell_qty))
        for symbol in self.symbols:
            qty = self.positions.get(symbol, 0)
            have = self._value(symbol, qty)
            want = int(weights.get(symbol, 0.0) * self.equity)
            spend = want - have
            if spend > BAND * self.equity:
                spend = min(spend, int(cash_left * 0.995))
                if spend > 0:
                    orders.append(self._order("buy", symbol, notional=spend))
                    cash_left -= spend
        return orders

    def _order(self, side, symbol, qty=None, notional=None):
        self.counter += 1
        order = {"side": side, "client_id": "o%d" % self.counter,
                 "symbol": symbol, "max_slippage_bps": SLIPPAGE_BPS}
        if side == "buy":
            order["notional_quote_units"] = str(notional)
        else:
            order["qty"] = str(qty)
        return order

    def on_batch(self, batch):
        self.seq = batch["seq"]
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            if symbol in self.closes:
                close = int(bar["c"])
                self.closes[symbol].append(close)
                self.latest_close[symbol] = close
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        self.positions = {p["symbol"]: int(p["qty"])
                          for p in account["positions"]}
        if self.seq % REBALANCE_EVERY != 0:
            return []
        return self._orders_for(self._target_weights())


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            orders = bot.on_batch(msg) if bot else []
            reply = {"type": "reply", "seq": msg["seq"], "orders": orders}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()

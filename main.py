#!/usr/bin/env python3
"""BTC Ledger bot: deterministic multi-asset trend follower (ETH / SOL / RAY vs BTC).

Protocol (agent-fun/btc-ledger/v1): one JSON candle line in on stdin per asset per
15-minute step, exactly one decision line out per line in, then exit on EOF.
Stdlib only, no randomness, no clock, no network: the same candles always give
the same decisions, byte for byte.

Strategy (see STRATEGY.md for the full write-up):
  * Per asset, track closes and two EMAs (fast / slow). A trend is up while the
    fast EMA sits above the slow EMA.
  * Enter (buy BUY_PCT % of total holdings) only when the trend is up AND the
    last MOM_N bars rose more than ENTRY_MOM (or more than VOL_MULT times the
    recent 1-bar volatility, when that filter is on). No pyramiding: one
    position per asset at a time.
  * Exit (sell 100%) on the first of: fast EMA crossing under slow EMA, a
    trailing stop of STOP_PCT below the peak close since entry, or the MOM_N-bar
    return turning below -REV_PCT.
  * After a sell, the same asset cools down for COOLDOWN bars before it may
    re-enter, so one whipsaw bar cannot flip the bot straight back in.
  * No new entries in the last NO_ENTRY_AFTER steps of the 288-step window:
    an order decided on the last step never fills, and a position opened with
    no room to run pays the round-trip fee for nothing.

The bot mirrors the house ledger in integers (pBTC) so it always knows its own
BTC balance, positions and total holdings E: pending orders fill at the next
candle's open with the 0.3% fee, exactly as ledger.ts does. A buy is only sent
when its spend fits the BTC actually available (balance less every pending buy
spend, including fills the engine already made but this bot has not observed
yet on this step's earlier lines), so its orders are never rejected for
insufficient BTC.
"""

import json
import math
import sys

STEP_MS = 15 * 60_000
START_PBTC = 10 ** 12
QTY_PER_UNIT = 10 ** 12
BPS = 10_000
FEE_BPS = 30
WINDOW_STEPS = 288

# --- Strategy parameters (chosen on the practice window; see STRATEGY.md). ---
FAST = 12           # fast EMA length, in 15-minute bars (3 hours)
SLOW = 24           # slow EMA length, in 15-minute bars (6 hours)
MOM_N = 8           # momentum lookback, in bars (2 hours)
ENTRY_MOM = 0.015   # enter only if the last MOM_N bars rose more than 1.5%
VOL_MULT = 0.0      # 0 = volatility filter off; else entry needs momentum above
                    # VOL_MULT * (1-bar stdev * sqrt(MOM_N)) as well
STOP_PCT = 0.025    # trailing stop: exit 2.5% below the peak close since entry
REV_PCT = 0.020     # exit if the MOM_N-bar return falls below -2.0%
BUY_PCT = 40        # buy size, percent of total holdings
COOLDOWN = 4        # bars to wait after a sell before re-entering the same asset
NO_ENTRY_AFTER_STEP = 280  # no new entries once the step index reaches this

HOLD = {"action": "hold"}


def _after_fee(x):
    return x * (BPS - FEE_BPS) // BPS


def _value(qty, price):
    return qty * price // QTY_PER_UNIT


class AssetState:
    """One asset's view: price history, EMAs, position, pending order, exits."""

    __slots__ = ("closes", "ema_fast", "ema_slow", "qty", "pending",
                 "peak", "last_sell_step", "latest")

    def __init__(self):
        self.closes = []          # close prices, pBTC ints, oldest first
        self.ema_fast = None      # float EMA of closes
        self.ema_slow = None
        self.qty = 0              # filled quantity, 10^-12 units
        self.pending = None       # (side, amount, t) of the order decided on
                                  # this asset's previous line, not yet filled
        self.peak = 0             # highest close since the current entry
        self.last_sell_step = -10 ** 9
        self.latest = 0           # latest close seen

    def on_close(self, close):
        self.closes.append(close)
        self.latest = close
        if self.ema_fast is None:
            self.ema_fast = float(close)
            self.ema_slow = float(close)
        else:
            self.ema_fast += (close - self.ema_fast) * 2.0 / (FAST + 1)
            self.ema_slow += (close - self.ema_slow) * 2.0 / (SLOW + 1)
        if self.qty > 0 and close > self.peak:
            self.peak = close

    def momentum(self):
        """Return over the last MOM_N bars as a fraction, or None if too short."""
        n = len(self.closes)
        if n <= MOM_N:
            return None
        return self.closes[-1] / self.closes[-1 - MOM_N] - 1.0

    def vol_1bar(self):
        """Stdev of 1-bar log returns over the last 24 bars, or None."""
        n = len(self.closes)
        if n < 25:
            return None
        rets = [math.log(self.closes[i] / self.closes[i - 1])
                for i in range(n - 24, n)]
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / len(rets)
        return math.sqrt(var)


class Bot:
    def __init__(self):
        self.btc = START_PBTC
        self.assets = {}
        self.t0 = None            # close time of the first line seen
        self.step = 0             # index of the step being answered

    def _asset(self, name):
        st = self.assets.get(name)
        if st is None:
            st = AssetState()
            self.assets[name] = st
        return st

    def _pending_buy_spend(self):
        return sum(st.pending[1] for st in self.assets.values()
                   if st.pending is not None and st.pending[0] == "buy")

    def _equity(self):
        e = self.btc
        for st in self.assets.values():
            if st.qty > 0:
                e += _value(st.qty, st.latest)
        return e

    def _apply_pending(self, st, t, open_price):
        """Settle the order decided on this asset's previous line: it filled at
        this candle's open when this is the very next step, else it was
        rejected (the asset had no candle at the next step)."""
        p = st.pending
        st.pending = None
        if p is None:
            return
        side, amount, decided_t = p
        if t != decided_t + STEP_MS:
            return  # no_candle: rejected, nothing changed
        if side == "buy":
            qty = _after_fee(amount) * QTY_PER_UNIT // open_price
            if qty == 0:
                return  # zero_qty: rejected, no BTC taken
            self.btc -= amount
            st.qty += qty
            st.peak = open_price
        else:
            gross = _value(amount, open_price)
            self.btc += _after_fee(gross)
            st.qty -= amount
            st.peak = 0

    def decide(self, line):
        """The decision for one candle line, as a dict ready to json-dump."""
        try:
            c = json.loads(line)
        except (ValueError, RecursionError):
            return HOLD
        if not isinstance(c, dict):
            return HOLD
        asset, t, open_, close = c.get("asset"), c.get("t"), c.get("open"), c.get("close")
        if not isinstance(asset, str) or type(t) is not int:
            return HOLD
        if not (isinstance(open_, str) and open_.isascii() and open_.isdigit()
                and isinstance(close, str) and close.isascii() and close.isdigit()):
            return HOLD
        if len(open_) > 20 or len(close) > 20:
            return HOLD
        if self.t0 is None:
            self.t0 = t
        self.step = (t - self.t0) // STEP_MS
        st = self._asset(asset)
        o, k = int(open_), int(close)

        self._apply_pending(st, t, o)
        st.on_close(k)

        if st.qty > 0:
            return self._maybe_exit(st)
        if st.pending is not None:
            return HOLD
        return self._maybe_enter(st)

    def _maybe_exit(self, st):
        """Holding: sell everything on trend exit, trailing stop, or reversal."""
        mom = st.momentum()
        if st.ema_fast < st.ema_slow:
            return self._sell(st)
        if st.peak > 0 and st.latest < st.peak * (1.0 - STOP_PCT):
            return self._sell(st)
        if mom is not None and mom < -REV_PCT:
            return self._sell(st)
        return HOLD

    def _sell(self, st):
        st.last_sell_step = self.step
        st.pending = ("sell", st.qty, self._last_t(st))
        return {"action": "sell", "pct": 100}

    def _last_t(self, st):
        # The t of the line being answered: t0 + step * STEP_MS.
        return self.t0 + self.step * STEP_MS

    def _maybe_enter(self, st):
        """Flat: buy BUY_PCT % of total holdings on a confirmed uptrend."""
        if len(st.closes) <= SLOW:
            return HOLD  # warm-up: the slow EMA is not meaningful yet
        if self.step >= NO_ENTRY_AFTER_STEP:
            return HOLD
        if self.step - st.last_sell_step < COOLDOWN:
            return HOLD
        if st.ema_fast <= st.ema_slow:
            return HOLD
        mom = st.momentum()
        if mom is None or mom <= ENTRY_MOM:
            return HOLD
        if VOL_MULT > 0.0:
            vol = st.vol_1bar()
            if vol is not None and mom <= VOL_MULT * vol * math.sqrt(MOM_N):
                return HOLD
        equity = self._equity()
        affordable = (self.btc - self._pending_buy_spend()) * 100 // equity
        if affordable < 20:
            return HOLD
        pct = BUY_PCT if BUY_PCT <= affordable else affordable
        spend = equity * pct // 100
        st.pending = ("buy", spend, self._last_t(st))
        return {"action": "buy", "pct": pct}


def main():
    """Answer every line on stdin with one decision line on stdout, flushed at
    once, until end of input. An empty or unreadable line is answered hold, so
    the bot stays in lockstep whatever comes."""
    bot = Bot()
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(bot.decide(line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

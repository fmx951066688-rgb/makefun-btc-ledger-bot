# BTC Ledger Bot — Trend Follower for ETH / SOL / RAY vs BTC

[![make.fun bounty](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/fmx951066688-rgb/makefun-btc-ledger-bot/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/fmx951066688-rgb/makefun-btc-ledger-bot/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

Entry for the [BTC Ledger: Trade 14 Assets, Keep the Most BTC](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4) bounty on [make.fun](https://make.fun) — a $50 prize, 3 places, final 2026-12-11 20:00 Beijing time.

The bot starts with 1 BTC of paper money and trades ETH, SOL and RAY against
BTC on 15-minute candles, paying a 0.3% fee per trade. It is scored on the BTC
it finishes with times (1 − worst drawdown). This bot is a deterministic
trend follower: it only holds an asset while its fast EMA sits above its slow
EMA and its 2-hour momentum is strong, and it exits on a trend reversal, a
2.5% trailing stop, or a momentum reversal — otherwise it sits in BTC, which
cannot draw down. See [STRATEGY.md](STRATEGY.md) for the full rules.

## Local backtest (practice window, 2026-12-01 – 2026-12-04, 288 steps)

| Bot | Final BTC | Score (final × (1 − DD)) | Worst drawdown | Trades |
| --- | --- | --- | --- | --- |
| **This bot** | **1.068982** | **1.048793** | **1.89%** | 9 |
| hold baseline | 1.000000 | 1.000000 | 0.00% | 0 (not prize-eligible) |
| momentum baseline | 0.787967 | 0.620892 | 21.20% | 440 |

The practice window rallied ~+9–12% in all three assets on its last day; the
bot caught the rally at ~40% of holdings per asset and gave back under 2%.
A reversed-time stress test (the same candles played backwards, a synthetic
down-trend) still finished at 0.971 BTC with a 3.85% drawdown — the exits cap
the damage when no uptrend exists.

## Files

- `main.py` — the bot. Stdlib only, no randomness, no clock, no network.
  Reads candle lines on stdin, writes one decision per line on stdout.
- `backtest.py` — local grader: a byte-exact Python mirror of the house
  `LedgerEngine` that drives the real `main.py` as a subprocess in lockstep
  over the practice dataset (no Docker needed).
- `STRATEGY.md` — how the bot decides, parameter by parameter.
- `LICENSE` — MIT.

## Run it

```sh
# Full local backtest on the practice dataset (needs the kit at the path in
# backtest.py); run twice and compare decision-log hashes for determinism:
python3 backtest.py --twice

# Or drive the bot by hand, one candle line per line on stdin:
python3 main.py < candles.ndjson
```

## License

MIT — see [LICENSE](LICENSE).

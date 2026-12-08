# STRATEGY.md — how this bot decides

## The game

The bot starts with 1 BTC of paper money and answers one line per 15-minute
candle of ETH, SOL and RAY quoted in BTC (`{"action":"hold"}` or
`{"action":"buy"|"sell","pct":N}`, N a whole number 20–100, % of total
holdings). Every trade fills at the next candle's open with a 0.3% fee. The
score is final BTC × (1 − worst drawdown), so a trade must earn its fee *and*
its drawdown: sitting in BTC is free (no drawdown), holding a falling asset
is doubly expensive. The bot therefore trades rarely, only with a confirmed
trend behind it, and exits fast when the trend breaks.

## Rules

Per asset, the bot keeps the closes it has seen and two EMAs of them:

| Parameter | Value | Meaning |
| --- | --- | --- |
| `FAST` | 12 bars (3 h) | fast EMA length |
| `SLOW` | 24 bars (6 h) | slow EMA length |
| `MOM_N` | 8 bars (2 h) | momentum lookback |
| `ENTRY_MOM` | +1.5% | enter only if the last `MOM_N` bars rose more than this |
| `STOP_PCT` | 2.5% | trailing stop below the peak close since entry |
| `REV_PCT` | −2.0% | exit if the `MOM_N`-bar return falls below this |
| `BUY_PCT` | 40% | buy size, % of total holdings |
| `COOLDOWN` | 4 bars (1 h) | wait after a sell before re-entering the same asset |
| `NO_ENTRY_AFTER_STEP` | 280 | no new entries in the last 8 steps of the 288-step window |

**Enter** (flat, no pending order): the slow EMA is warmed up (more than
`SLOW` closes seen), the fast EMA is above the slow EMA, the `MOM_N`-bar
return exceeds `ENTRY_MOM`, the cooldown since the last sell has passed, and
the step index is below `NO_ENTRY_AFTER_STEP`. Then buy `BUY_PCT`% of total
holdings — or less, if that is all the BTC balance affords (never under 20%,
or it holds instead). No pyramiding: one position per asset at a time.

**Exit** (holding): sell 100% on the first of — fast EMA crossing under slow
EMA; the close falling `STOP_PCT` below the highest close since entry
(trailing stop); or the `MOM_N`-bar return dropping below `−REV_PCT`.

**Never trade** on the last steps: an order decided on the last step never
fills, and a position opened with no room to run pays the round-trip fee for
nothing.

## Knowing its own books

The bot never sees its balance — it mirrors the house ledger in exact
integers (pBTC) instead: BTC balance, quantity per asset, latest close per
asset, and the one order pending per asset. A pending order fills at the next
candle's open with the 0.3% fee, exactly as the rules say; an asset whose
next line comes later than one step on had its order rejected, so nothing is
applied. A buy is only sent when its spend fits the BTC actually available
(balance less every pending buy spend, including fills the engine already
made but this bot has not observed yet on this step's earlier lines), so its
orders are never rejected for insufficient BTC. On the practice window it had
0 rejected orders in 9 trades.

## Determinism

No randomness, no clock, no network, no floats in any money math (floats are
used only for the EMA/momentum indicators, which are pure functions of the
candles). The same candles always produce the same decisions: two local runs
give byte-identical decision logs (sha256
`8d7bf2cc936742885f9040097349d8612febffe0b11f07ab60b45018618244dd`).

## How the parameters were chosen

Grid-searched on the practice window only (2,916 combinations, then 216
around the best region). The chosen values sit in the middle of a broad
plateau — neighbours scoring 1.039–1.049 — not on an isolated peak, so they
do not depend on one lucky bar of the practice data. A reversed-time stress
test (same candles backwards, a synthetic down-trend) still finishes at
0.971 BTC with a 3.85% worst drawdown: the exits, not the entries, are what
protect the score when no uptrend exists.

## Practice-window result

Final BTC 1.068982, score 1.048793, worst drawdown 1.89%, 9 trades, 0
rejected, 0.013575 BTC fees. Baselines on the same window: hold 1.000000
(0 trades, not prize-eligible), momentum 0.620892 (440 trades, 21.20%
drawdown).

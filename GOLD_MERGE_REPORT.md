# Gold research, round 2: trend lines, world setups, merged bots

XAUUSD, 0.01 lot ($1 per $1 move), real bar spreads. M5/M15 data runs Mar 24 – Dec 4 2026 (8 months); M1 data runs Aug 26 – Dec 4.
**Robust** means the setup made money in the first 60% and the last 40% of the data and in all three thirds, with
profit factor ≥ 1.1 and at least 0.3 trades a day. **Tick check** means each trade was replayed on real bid/ask ticks
from Nov 16 to Dec 4.
These are backtests, not a promise. I'm not a licensed financial advisor.

## 1. New single setups (16 types, 4,785 runs)

| Setup | Best version | Weaker half $/day | Worst day | Max drawdown |
|---|---|---|---|---|
| CCI 20 | M5, trailing exit, all hours | +5.98 | −101 | −295 |
| Stochastic 14-3 | M5, NY, with trend | +5.59 | −105 | −234 |
| Trend-line bounce | M5, 5-bar swings, with trend | +4.92 | −94 | −500 |
| NR7 breakout | M15, London+NY | +4.56 | −183 | −503 |
| Trend-line break | best version | +4.32 | – | – |
| Connors 3-bar dip | M5 | +4.15 | −101 | −524 |
| EMA ribbon pullback | M15 | +4.03 | −160 | −449 |
| Floor pivots (break) | M5, Asia | +3.58 | **−41** | **−87** |
| Ichimoku TK cross | M15 | +3.52 | −128 | −488 |
| Parabolic SAR | M5 | +3.40 | −82 | −219 |
| Heikin-Ashi, ADX, TTM squeeze, Engulfing, ICT Silver Bullet, Pin bar | – | below +3.40 | – | – |

VWAP and other volume setups weren't tested because the gold data has no volume.
**The two best single setups are still #8 Inside-bar break (+$7.32/day) and #7 Fade big candle (+$6.68/day).**

## 2. Merged setups (4,675 runs)

| Merge | Weaker half $/day | Worst day | Max drawdown | Tick check |
|---|---|---|---|---|
| Vote: 3 of the top 8 M5 setups agree, trailing exit | +6.99 | −124 | −318 | +4.66 (bars said +12.93) |
| Pair: Break of structure + Donchian 20, M5, all hours | +6.67 | −110 | −418 | **+13.52** |
| Pair: Break of structure + Donchian 20, M5, Asia | +5.51 | −67 | −292 | +9.61 |
| **Pair: Inside-bar + Donchian 20, M5, Asia** | +4.47 | **−35** | **−139** | +8.85 |
| Vote: 2 of 8 M5, London+NY | +5.10 | −147 | −481 | **−16.51** (failed) |
| Vote: 2 of 8 M15 | +5.82 | −129 | −652 | −4.75 (failed) |

Merging setups mostly **cuts the number of trades and the worst day**, but doesn't raise profit much. The
lowest-risk result is **Inside-bar + Donchian (Asia hours)**.

## 3. Portfolios (several bots running side by side)

When picked with hindsight on all 8 months, 6 bots show +$26.77/day. **Re-picked honestly** (chosen on the first
60% only, then graded on the last 40%, which it never saw):

| Bots | Picked on first 60% | Unseen last 40% | Worst day | Max drawdown |
|---|---|---|---|---|
| 1 | +5.39 | +0.87 | −26 | −50 |
| 2 | +9.47 | +3.04 | −49 | −115 |
| 3 | +14.78 | +4.03 | −73 | −208 |
| 4 | +18.62 | +4.93 | −109 | −219 |
| 6 | +27.70 | **+8.45** | −147 | −353 |

Out of sample, profit fell by about 70%. That is the normal fate of "best combination" searches. Even then a
6-bot portfolio stayed positive, but its −$147 worst day and −$353 drawdown are more than a $200 account can take
at 0.01 lot per bot.

## Bottom line

- No new setup or merge clearly beats the two you already run (#7 and #8).
- The only new candidate worth trying on demo is **Inside-bar + Donchian 20 (M5, Asia 00:00–07:00 UTC)**:
  - small worst day (−$35) and drawdown (−$139);
  - tick check +$8.85/day;
  - about 1 trade a day.
- Multi-bot portfolios do add up, but they need a bigger account ($500+) to survive their worst days.

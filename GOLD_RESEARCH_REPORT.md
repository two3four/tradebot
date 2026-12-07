# Gold (XAUUSD) bot research: overnight report

**Question:** which gold bot can make about **$8-10 a day** on a **$200 or $500** account?
**Short answer:** no single bot reliably makes $8-10/day at the smallest lot. **Two bots together at 0.01 lot each**
got there in testing (about $11-14/day over the last ~70 trading days). On **$500** that looks survivable. On **$200**
the chance of losing half the account within 2 months is about **1 in 10**.

> Everything here is from tests on past prices (plus a tick-by-tick replay of the last 3 weeks), not a promise of future
> results. Run any of these on the demo account first. This is research, not financial advice.

## What was tested
- **6,655 bot setups**: 19 strategy types x entry settings x 10 exit styles x 5 trading-hour windows.
- **Strategy types:** trend pullback, EMA cross, Donchian breakout, London and New York opening-range breakouts, Asia range
  breakout, Bollinger bounce, RSI-2 dips, momentum candles, fading big candles, inside-bar breaks, Supertrend, previous-day
  high/low, MACD, and **smart-money concepts**: fair value gaps (FVG), order blocks, break of structure, liquidity sweeps,
  plus **Fibonacci 38-79% pullbacks**.
- **Exits:** fixed stop/target (1x1 up to 3x2 ATR), breakeven at +0.5R, trailing stops, and a time stop.
- **Hours (UTC):** all day, London+NY (07-17), London (07-12), New York (12-18), Asia (00-07).
- **Data (real Exness XAUUSDm prices with real spreads):** M15 for 2 years (Oct 2024 - Dec 2026), M5 for 8 months,
  M1 for 100 days, plus 6.8 million real ticks (Nov 16 - Dec 4) for the final check.
- **0.01 lot fixed** in all tests ($1 per $1 gold move). Results scale with lot size, losses included.

## How results were judged (to avoid lucky winners)
1. **Tune / test split:** first 60% of each data set to tune, last 40% never used to choose anything.
   Gold **rose strongly** in most tune periods and **fell hard** (about 4,700 to 3,795) in the test periods, so a winner had to
   survive both directions.
2. **Every third:** the full period was cut into three parts. "Robust" means profitable in **all three**.
3. **$/day is the weaker half** (the lower of tune and test), not the best-looking number.
4. **Tick replay:** the top 15 were replayed on real bid/ask ticks. M5/M15 results matched the bar test almost exactly.
   M1 results came out a bit lower, as expected.
5. **Account risk:** a Monte Carlo simulation (4,000 random 60-day sequences built from the real daily results) measures the
   chance of the account falling to **half**.

**Results:** 1,335 of 6,655 setups were profitable in both halves, and **434 in every third** as well. Most setups lose:
the typical (median) result for nearly every strategy type is below zero.

## Strategy types compared
| Strategy type | Tests | Profitable in both halves | Profitable in every third | Best (weaker half), $/day | Typical (median), $/day |
|---|---|---|---|---|---|
| Inside-bar break | 220 | 42 | 18 | +7.32 | -0.33 |
| Fade big candle | 495 | 54 | 26 | +6.68 | -0.78 |
| Donchian breakout | 440 | 143 | 70 | +5.60 | -0.20 |
| SMC break of structure | 330 | 72 | 40 | +5.41 | -0.27 |
| SMC order block | 495 | 76 | 12 | +4.94 | -0.75 |
| Momentum candle | 660 | 131 | 62 | +4.71 | -0.51 |
| EMA cross | 495 | 110 | 50 | +4.46 | -0.20 |
| Supertrend flip | 330 | 85 | 31 | +4.21 | -0.18 |
| RSI-2 dip in trend | 220 | 85 | 37 | +3.62 | +0.90 |
| Trend pullback | 330 | 91 | 48 | +3.46 | +0.16 |
| SMC liquidity sweep | 330 | 60 | 25 | +3.02 | -1.42 |
| SMC fair value gap | 495 | 108 | 43 | +2.97 | -0.15 |
| Fibonacci pullback | 330 | 88 | 39 | +2.79 | -0.12 |
| London open ORB | 220 | 26 | 5 | +2.73 | +0.00 |
| MACD cross | 110 | 26 | 5 | +2.36 | -0.05 |
| Asia range break | 220 | 61 | 22 | +2.16 | +0.24 |
| Bollinger bounce | 495 | 26 | 5 | +1.99 | -1.54 |
| Prev-day high/low | 220 | 33 | 16 | +1.19 | -0.28 |
| New York open ORB | 220 | 18 | 1 | +1.13 | +0.00 |

**Smart-money concepts and Fibonacci:** some settings worked (break of structure was the best SMC idea, +$5.41/day on M5
in Asia hours). Most FVG, order block, sweep and Fibonacci settings lost money (medians below zero). They are not magic,
just another set of entry rules.

## The best combinations for $8-10/day (0.01 lot per bot, Aug 27 - Dec 4, ~70 trading days)
| Combination | $/day | Up days | Worst day | Max drawdown | $200: chance to lose half in 60 days | $500: same |
|---|---|---|---|---|---|---|
| **A** Fade big candle, M1, NY hours (one bot) | +6.87 | 43 of 70 | -45 | -67 | 3.9% | 0.1% |
| **A + B** (B = SMC break of structure, M1, NY hours) | +11.44 | 44 of 72 | -70 | -163 | 10.2% | 0.5% |
| **A + Inside-bar break M5** | +13.69 | 41 of 72 | -62 | -107 | 11.3% | 0.8% |
| **A + SMC break of structure M5 (Asia)** | +11.93 | 48 of 72 | -93 | -128 | 9.9% | 0.7% |
| A + B + SMC BOS M5 + Momentum M5 (4 bots) | +21.22 | 46 of 72 | -111 | -112 | 10.9% | 1.3% |

These 70 days were an unusually lively, falling gold market, and the bots did better than their longer-term averages.
Over the full 8 months, **Inside-bar break M5** averaged +$7.32/day (weaker half) with a deepest drop of -$267 at 0.01 lot.

## Recommendation
- **Best single bot: "Fade big candle" on M1, New York hours (12:00-18:00 UTC).** When a 1-minute candle is 2x the normal
  size, trade the snap-back. Stop 3x ATR, target 2x the stop. About **+$6.7/day at 0.01 lot**, small drawdowns (-$67),
  and confirmed on real ticks (+$10.18/day in the last 3 weeks). Caveat: only 100 days of M1 data exist.
  It agrees with the earlier finding that heavy gold candles snap back more often than they continue.
- **For $8-10/day: run A plus one M5 bot**, either "Inside-bar break M5 (trailing stop)" or "SMC break of structure M5
  (Asia hours)", at **0.01 lot each**.
  - **With $500:** the simulated chance of losing half in 2 months is under 1%. Expect losing days of -$60 to -$90.
  - **With $200:** about a **1 in 10** chance of losing half in 2 months. Doable on demo, risky with real money.
- **Don't** raise one bot to 0.02-0.05 lot to reach the target. It doubles or quintuples every loss, and most single bots
  would then have a 15-60% chance of halving a $200-500 account.

## Top 50 distinct bot setups
Robust ones only (profitable in tune, test and every third, profit factor at least 1.1, at least 0.3 trades/day).
The best variant of each idea, sorted by $/day in the weaker half. 0.01 lot.

| # | Bot (strategy, timeframe, settings, exit, hours) | $/day at 0.01 lot | Trades/day | Win % | Worst day | Max drawdown | Thirds ($/day) | $200: chance to lose half in 60 days | $500: same | Tick check (last 3 weeks) |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | Inside-bar break M5 (False,) trail-wide all | +7.32 | 6.2 | 52 | -71 | -267 | +5.39/+10.18/+7.48 | 38% | 10% | +27.95/day |
| 2 | Fade big candle M1 (2.0,) 3x2 ny | +6.68 | 2.4 | 42 | -45 | -67 | +5.61/+7.32/+7.68 | 4% | 0% | +10.18/day |
| 3 | Donchian breakout M15 (20, False) 3x2 all | +5.60 | 1.5 | 37 | -221 | -594 | +1.43/+12.52/+3.04 | 50% | 22% | +2.93/day |
| 4 | SMC break of structure M5 (False,) 2x3 asia | +5.41 | 2.9 | 30 | -85 | -264 | +9.05/+3.41/+7.00 | 26% | 4% | +8.26/day |
| 5 | SMC order block M5 (50, False) 3x2 asia | +4.94 | 1.8 | 40 | -61 | -205 | +6.61/+7.47/+3.71 | 25% | 3% | +0.82/day |
| 6 | Momentum candle M5 (1.0, True) 3x2 asia | +4.71 | 2.2 | 38 | -76 | -289 | +6.12/+4.73/+4.91 | 33% | 7% | +12.28/day |
| 7 | Donchian breakout M5 (20, False) 3x2 asia | +4.50 | 2.4 | 39 | -80 | -282 | +4.02/+3.44/+8.31 | 33% | 7% | +12.48/day |
| 8 | EMA cross M5 (9, 21, False) 2x2 all | +4.46 | 5.9 | 35 | -102 | -272 | +3.62/+5.94/+7.57 | 42% | 12% | +26.25/day |
| 9 | SMC break of structure M15 (False,) 3x2 london_ny | +4.31 | 1.2 | 36 | -171 | -497 | +0.68/+11.00/+3.15 | 52% | 21% | +14.34/day |
| 10 | Supertrend flip M5 (10, 3.0) 3x2 asia | +4.21 | 1.6 | 38 | -74 | -204 | +3.46/+6.09/+3.31 | 25% | 4% | -0.70/day |
| 11 | Momentum candle M5 (1.5, False) 2x2 all | +3.71 | 5.8 | 36 | -101 | -285 | +4.09/+5.22/+5.56 | 43% | 13% | +25.80/day |
| 12 | Inside-bar break M5 (True,) 2x2 all | +3.54 | 4.7 | 35 | -83 | -312 | +6.78/+5.17/+0.56 | 42% | 13% | +16.12/day |
| 13 | Inside-bar break M15 (False,) 3x2 london | +3.35 | 0.6 | 40 | -94 | -349 | +0.28/+9.73/+2.67 | 31% | 5% | -5.12/day |
| 14 | Momentum candle M1 (1.5, False) 2x2 12-bar asia | +3.07 | 10.3 | 48 | -43 | -114 | +2.42/+3.69/+3.64 | 9% | 0% | -2.29/day |
| 15 | SMC break of structure M1 (False,) 3x2 ny | +3.04 | 6.3 | 35 | -69 | -185 | +2.87/+4.05/+7.11 | 29% | 6% | +12.61/day |
| 16 | Trend pullback M15 (6,) trail-wide all | +3.02 | 1.2 | 52 | -77 | -259 | +0.69/+5.93/+2.53 | 30% | 4% | – |
| 17 | SMC fair value gap M15 (30, False) 3x2 all | +2.97 | 1.2 | 38 | -259 | -854 | +0.84/+6.53/+5.69 | 54% | 25% | – |
| 18 | SMC fair value gap M5 (30, False) trail-wide all | +2.94 | 6.5 | 51 | -85 | -360 | +1.66/+3.94/+5.43 | 55% | 21% | – |
| 19 | SMC order block M5 (150, True) 3x2 london | +2.88 | 1.1 | 38 | -46 | -146 | +5.08/+1.34/+2.48 | 22% | 2% | – |
| 20 | SMC order block M5 (50, True) 3x2 london | +2.88 | 1.1 | 38 | -46 | -141 | +5.08/+1.34/+2.61 | 23% | 2% | – |
| 21 | Fade big candle M1 (1.5,) 3x2 ny | +2.88 | 4.8 | 36 | -139 | -183 | +0.72/+4.32/+7.87 | 26% | 5% | – |
| 22 | SMC fair value gap M5 (30, True) 3x2 asia | +2.86 | 1.5 | 38 | -78 | -251 | +3.82/+0.56/+5.86 | 40% | 11% | – |
| 23 | Trend pullback M5 (3,) 1.5x2+BE all | +2.79 | 8.3 | 67 | -65 | -150 | +6.02/+2.87/+2.83 | 25% | 3% | – |
| 24 | Supertrend flip M5 (20, 4.0) 2x2+BE all | +2.77 | 4.3 | 67 | -57 | -158 | +2.58/+2.53/+3.64 | 23% | 3% | – |
| 25 | London open ORB M15 (420, 60) 3x2 london_ny | +2.73 | 0.9 | 35 | -96 | -705 | +0.86/+7.13/+0.45 | 54% | 18% | – |
| 26 | Fibonacci pullback M15 (0.618, 0.786) trail all | +2.70 | 3.0 | 51 | -188 | -496 | +0.02/+4.08/+4.12 | 45% | 13% | – |
| 27 | RSI-2 dip in trend M5 (10, 90) 2x2 ny | +2.69 | 2.0 | 37 | -53 | -174 | +2.16/+5.12/+2.36 | 28% | 4% | – |
| 28 | EMA cross M15 (9, 21, False) 3x2 all | +2.67 | 1.0 | 34 | -280 | -619 | +1.93/+4.31/+1.85 | 58% | 29% | – |
| 29 | Donchian breakout M5 (10, True) 2x2 ny | +2.63 | 2.7 | 36 | -83 | -271 | +2.90/+5.15/+0.79 | 46% | 14% | – |
| 30 | Donchian breakout M15 (55, True) 3x2 all | +2.63 | 1.1 | 39 | -221 | -799 | +1.84/+3.02/+5.35 | 52% | 20% | – |
| 31 | SMC break of structure M5 (True,) 1.5x2 ny | +2.53 | 1.3 | 40 | -48 | -130 | +1.84/+4.46/+1.89 | 12% | 0% | – |
| 32 | Momentum candle M5 (1.5, True) 2x2 all | +2.53 | 4.1 | 36 | -90 | -236 | +2.31/+5.64/+2.19 | 49% | 16% | – |
| 33 | Fibonacci pullback M5 (0.618, 0.786) 2x3 ny | +2.49 | 1.5 | 29 | -84 | -234 | +0.07/+6.36/+3.41 | 32% | 6% | – |
| 34 | Trend pullback M15 (3,) 2x3 all | +2.44 | 1.2 | 29 | -105 | -510 | +0.53/+6.65/+1.99 | 47% | 13% | – |
| 35 | RSI-2 dip in trend M15 (10, 90) trail all | +2.39 | 3.3 | 50 | -107 | -388 | +1.12/+4.84/+1.67 | 45% | 14% | – |
| 36 | RSI-2 dip in trend M5 (5, 95) 3x2 london | +2.38 | 0.8 | 41 | -80 | -216 | +2.83/+2.29/+5.44 | 16% | 0% | – |
| 37 | Donchian breakout M15 (10, True) trail-wide asia | +2.38 | 1.2 | 54 | -92 | -499 | +2.29/+2.56/+2.67 | 32% | 6% | – |
| 38 | MACD cross M5 (True,) 3x2 all | +2.36 | 1.7 | 36 | -88 | -318 | +3.01/+3.36/+1.10 | 43% | 12% | – |
| 39 | Donchian breakout M15 (20, True) 3x2 london | +2.34 | 0.6 | 39 | -134 | -523 | +1.01/+3.03/+3.50 | 37% | 7% | – |
| 40 | SMC fair value gap M5 (100, True) trail-wide all | +2.31 | 5.5 | 51 | -92 | -397 | +0.74/+3.46/+4.64 | 56% | 25% | – |
| 41 | EMA cross M1 (20, 50, True) 2x3 asia | +2.18 | 2.2 | 33 | -31 | -62 | +3.65/+1.35/+1.71 | 2% | 0% | – |
| 42 | Asia range break M15 (False,) 3x2 london_ny | +2.16 | 0.6 | 40 | -125 | -420 | +2.40/+2.02/+5.33 | 29% | 4% | – |
| 43 | Supertrend flip M5 (10, 2.0) 3x2 asia | +2.12 | 1.9 | 37 | -67 | -190 | +5.41/+5.07/+2.02 | 34% | 6% | – |
| 44 | SMC break of structure M15 (True,) 3x2 all | +2.12 | 0.9 | 38 | -266 | -562 | +0.16/+6.25/+4.69 | 46% | 17% | – |
| 45 | Fibonacci pullback M15 (0.382, 0.618) 3x2 all | +2.12 | 0.9 | 38 | -352 | -929 | +0.51/+2.59/+4.99 | 58% | 27% | – |
| 46 | SMC order block M15 (50, False) 3x2 london_ny | +2.11 | 0.9 | 38 | -175 | -607 | +0.99/+5.73/+0.18 | 50% | 19% | – |
| 47 | EMA cross M5 (9, 21, True) 2x3 london_ny | +2.10 | 1.2 | 28 | -51 | -157 | +1.16/+4.24/+1.22 | 28% | 3% | – |
| 48 | Fibonacci pullback M15 (0.5, 0.618) 2x3 all | +2.04 | 1.3 | 29 | -319 | -951 | +0.94/+2.74/+3.16 | 56% | 25% | – |
| 49 | SMC fair value gap M15 (100, True) 2x3 all | +2.02 | 1.5 | 29 | -324 | -1405 | +0.62/+0.99/+4.79 | 59% | 30% | – |
| 50 | Bollinger bounce M5 (2.0, False) trail-wide ny | +1.99 | 2.1 | 52 | -75 | -234 | +4.70/+1.98/+3.18 | 40% | 10% | – |

*Thirds = $/day in each third of the data. Tick check = the same bot replayed on real ticks Nov 16 - Dec 4 (a falling,
volatile market, so these numbers are higher than usual).*

## Files
- `gold_research.py`: the test (all strategies, exits, hours). `gold_research_results.csv` has every one of the 6,655 runs.
- `gold_sizing.py` / `gold_sizing.csv`: account-size and Monte Carlo numbers.
- `gold_tick_verify.py` / `gold_tick_verify.csv`: tick replay of the top 15.

## Suggested next step
Build **bot #7 = Fade big candle M1 (NY hours)** and **bot #8 = Inside-bar break M5** (or SMC BOS M5 Asia), and run them on the
**demo at 0.01 lot for 2-4 weeks** alongside #6. Then compare their live results with this report before using real money.

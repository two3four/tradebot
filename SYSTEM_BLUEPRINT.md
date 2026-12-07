# Trading system blueprint: what was adopted, what was rejected, and why

Exness MT5 demo, about $190. The pasted institutional spec was used as a checklist, and **each item was kept
only if the data supported it.** These are backtests on past data, not a promise. I'm not a licensed financial
advisor.

## 1. Architecture (as it runs now)

```
 MT5 terminal (Exness) <──── prices, orders ────> bot.py x 4 processes (one per bot, own magic number)
      │                                              │  deterministic Python, no AI in the trading loop
      │                                              ├─ strategy.py  signals on CLOSED bars only (no look-ahead)
      │                                              ├─ guards.py    circuit breakers (below) before every entry
      │                                              ├─ risk gate    session, spread, daily loss, equity floor,
      │                                              │               max open, cooldown
      │                                              └─ manage()     breakeven / trailing / Friday flatten,
      │                                                              read from the broker every second
 dashboard.py (localhost) ── watchdog restarts kept bots ── github_sync.py ──> private repo ──> phone page
 autostart.ps1 (Windows task at logon) keeps MT5 + dashboard alive 24/7
 Research layer (offline): gold_research.py, gold_merge.py, validate.py, tick replays ──> configs
```

**State reconciliation:**
- Bots hold no position state of their own. Every loop they read open positions and today's deals from the
  broker, so a crash or restart can't desync them.
- Each order carries a per-signal-bar tag, so a duplicate entry for the same bar is refused.

## 2. Session map (winter time: EST = UTC−5, PKT = UTC+5)

| Window | UTC | New York (EST) | Pakistan (PKT) | What the bots do |
|---|---|---|---|---|
| Gold reopens (Sunday) | 23:00 Sun | 18:00 Sun | 04:00 Mon | Gold bots wait; weekday entries start at 00:00 UTC |
| Asia | 00:00–07:00 | 19:00–02:00 | 05:00–12:00 | #1, #8 trade. BTC spreads triple 10% of the time from 23:30 to 05:20 UTC (no effect on #6's results) |
| London open | 07:00–10:00 | 02:00–05:00 | 12:00–15:00 | #1, #8 trade |
| NY open + London overlap | 12:00–16:00 | 07:00–11:00 | 17:00–21:00 | **#7 active 12:00–18:00 UTC** (17:00–23:00 PKT), plus #1 and #8 |
| Gold daily break | 22:00–23:00 | 17:00–18:00 | 03:00–04:00 | Gold closed. No separate rollover block needed (no spread spike in 3 weeks of ticks) |
| **Friday pre-close** | 19:45 / **20:45** Fri | 14:45 / 15:45 | 00:45 / 01:45 Sat | Gold: no new entries from 19:45; **all gold positions closed at 20:45** (weekend-gap protection) |
| Weekend | Sat–Sun | Sat–Sun | Sat–Sun | Gold flat. #6 BTC keeps trading (24/7) |

## 3. Validation (walk-forward, Monte Carlo)

**Method:**
- 0.01 lot, real bar spreads, **$0.03 slippage** on entries and stop exits, Friday 20:45 flatten.
- **Walk-forward:**
  - Every step, the best settings from a grid (setup variant × 6 regime filters × 9 exits × 4 sessions) are
    chosen on past weeks only (M1: 6 weeks, M5: 12 weeks).
  - They are then traded on the next 2 weeks (M1) or 4 weeks (M5), which the selection never saw.
- **Frozen** = the bot's current live settings, scored on the same unseen weeks. Those settings were chosen
  earlier with hindsight over all the data, so frozen results are optimistic.
- **Monte Carlo:** 5,000 bootstrap resamples of days and trades, giving 5th / 50th / 95th percentiles.

| Bot | Method | $/day | Worst day | Max DD | Sharpe | PF | MC $/day 5–95% | Chance −$100 in 60 days |
|---|---|---|---|---|---|---|---|---|
| #1 Gold trend pullback (M1) | walk-forward | +3.09 | −17 | −34 | 3.6 | 1.70 | −0.24 … +6.92 | 0.4% |
| #1 | **frozen live** | **+0.35** | −66 | −78 | 0.3 | **1.02** | **−4.37 … +4.79** | **36.9%** |
| #7 Gold fade big candle (M1) | walk-forward | +2.84 | −26 | −40 | 3.1 | 1.39 | −0.92 … +6.64 | 4.5% |
| #7 | frozen live | +7.00 | −37 | −67 | 5.3 | 1.59 | +1.56 … +12.55 | 1.9% |
| #8 Gold inside-bar (M5) | walk-forward | **−2.70** | −44 | −345 | −3.2 | 0.69 | −4.64 … −0.61 | 82.5% |
| #8 | frozen live | +6.65 | −70 | −203 | 2.7 | 1.24 | +0.70 … +12.44 | 31.4% |
| #9 candidate (Inside-bar + Donchian) | walk-forward | +0.27 | −33 | −96 | 0.4 | 1.10 | −1.36 … +1.95 | 14.1% |

The out-of-sample period is 40 days for the M1 bots and 120 days for the M5 bots.

**What it means:**
- **#7 is the most trustworthy.**
  - Walk-forward picked the same core every time: candles ≥ 2× ATR, New York hours only.
  - It stays positive in walk-forward.
  - The Monte Carlo 5th percentile of the live settings is still positive.
- **#8 is fragile.**
  - The exact live settings work: +$6.65/day, and even the 5th percentile is +$0.70.
  - But re-tuning on 12-week windows lost money.
  - So the edge lives in one specific setting, not in "inside bars" in general.
  - Keep it at 0.01 lot and watch it; don't scale it up.
- **#1 has no proven edge with its current settings.**
  - Profit factor is 1.02.
  - There's a 37% chance of a −$100 stretch within 60 days.
- **#9 is rejected.** It falls apart out of sample.
- **#6 (BTC):**
  - 14 days of ticks showed about +$6/day.
  - A 10-week bar test of the current settings shows only **+$1.00/day on weekdays and +$1.52/day on weekends**,
    with a worst day of −$11.
  - It's real but small. Demo only.

## 4. Regime filters and exits

**Regime filters** (ADX trend/range, Hurst trending/mean-reverting, Garman-Klass volatility band):
- None of them improved all bots, and walk-forward picked a different one almost every window. That's noise,
  not an edge.
- **None were adopted.**

**Trailing vs fixed exits:** this is the one place the spec's idea is clearly confirmed.
- **#8** is a breakout, so it trends. The wide ATR trail (+$6.38/day) beats fixed targets (2×2: +$3.02) and
  chandelier stops (+$3.20). **Trailing kept.**
- **#7** is mean reversion. A fixed 3×ATR stop with 2R target (+$6.54/day) beats every trail (+$1.08 to +$2.38)
  and breakeven (−$0.46). **No trailing.**
- **Friday flatten:** #8 +$6.38/day with it vs +$5.14 without, and a smaller drawdown. For #7 and #9 it makes
  no difference. **Adopted for all gold bots.**
- **$0.03 slippage:** costs #8 about $0.60/day, and the others almost nothing.

## 5. Circuit breakers (guards.py, live on #1, #6, #7, #8)

| Guard | Setting | Notes |
|---|---|---|
| Spread limit | gold $0.35–0.60, BTC $20 | already existed |
| Whole-account daily kill switch | −20% of the day's starting balance | stops **all** bots' entries |
| Per-bot daily loss limit | 18–25% | already existed |
| Equity floor | $100 | already existed |
| Stale price feed | 60 s without a tick | entries refused |
| News-spike pause | 60-second move > 3× ATR (BTC 4×) → 10 min pause | off for #7, which trades exactly those spikes |
| Bad-fill halt | 3 fills worse than $0.30 (gold) / $30 (BTC) → stop for the day | |
| Slow-order warning | > 3 s round-trip | logged |
| Duplicate-order protection | one order per signal bar | |
| Friday flatten | 20:45 UTC, no entries after 19:45 | gold only |

**Spec items not met, and why:**
- **0.5–1.5% risk per trade:** impossible at this account size. The smallest gold trade (0.01 lot) risks
  $6–20, which is 3–10% of $190. That rule needs about $1,500 or more.
- **3% daily kill switch:** set to 20% instead; 3% would halt after one normal loss.
- **200 ms latency limit:** a home connection to a retail broker is often slower. The bot warns above 3 s
  rather than blocking.
- **VWAP / volume profile / CVD:** no real volume in the gold feed.
- **DXY / real-yield filters:** DXY is available, but it wasn't tested in this round.
- **HMM regimes:** too few data points to fit one without overfitting.

## 6. Recommendations

1. **Keep #7** (best evidence) and **#8** (one fragile setting; small size only) on demo.
2. **Don't take #1 to the real account.** Its current settings show no edge. Either stop it, or replace it once a
   version passes this same walk-forward test.
3. **Don't add #9.**
4. **#6 BTC:** keep on demo. Expect about $1–2/day, not $6+.
5. Re-run `validate.py` monthly as new data comes in. A bot whose walk-forward goes negative two months running
   gets stopped.

## 7. Machine learning (LightGBM, as used by many GitHub gold bots) — rejected

**Setup:** `ml_gold.py`.
- About 30 closed-bar features.
- Label: did +1.5×ATR come before −1.5×ATR, after spread?
- Walk-forward training, with the entry threshold chosen on held-back training data.
- Trades run through the same backtester: real spread, $0.03 slippage, Friday flatten.

**Result:** on unseen weeks the model's AUC averaged **about 0.50**, which is coin-flip.

| Model | Unseen days | Trades | $/day (0.01 lot) | Worst day | PF |
|---|---|---|---|---|---|
| LightGBM M5 | 120 | 707 | −0.93 | −132 | 0.96 |
| LightGBM M1 | 40 | 331 | −2.92 | −37 | 0.82 |

The model found patterns in the training weeks (inner-validation profit up to +$93) that weren't there in the next
weeks. That is exactly how ML bots with great published backtests fail live. **Not adopted.**

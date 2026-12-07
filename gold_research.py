"""Overnight gold (XAUUSDm) strategy research.

13 strategy families x entry settings x exits x sessions, on three timeframes:
  M1  ~100 days   (data/XAUUSDm_M1.csv)
  M5  ~8 months   (data/XAUUSDm_M5_long.csv)
  M15 ~2 years    (data/XAUUSDm_M15_long.csv)
Every run: fixed 0.01 lot ($1 per $1 gold move), real spread from the data, fill at next bar open,
SL assumed first if SL and TP sit inside one bar (conservative), one trade at a time.
Each data set is split: first 60% = TUNE, last 40% = TEST (never used to pick settings).
Output: gold_research_results.csv (one row per run) + gold_research_trades/<id>.csv for the top runs.
"""
from __future__ import annotations

import copy, itertools, json, os, sys, time
sys.path.insert(0, os.getcwd())
import numpy as np
import pandas as pd
from settings import load_config
from backtest import load_csv, resample, run
from strategy import compute_signals, ema, rsi, atr

OUT = "gold_research_results.csv"
TR_DIR = "gold_research_trades"
os.makedirs(TR_DIR, exist_ok=True)

base = load_config("config_cent.toml")
base["backtest"].update(initial_balance=1e6, contract_size=100.0, point=0.001, commission_per_lot=0.0, fixed_lots=0.01)
base["risk"].update(stop_if_equity_below=0, max_daily_loss_pct=1e9, max_trades_per_day=100000, daily_profit_target=0,
                    max_spread_points=600, cooldown_bars=0, breakeven_at_r=0, breakeven_offset_points=100,
                    trail_atr_mult=0, max_hold_minutes=0, close_at_profit=0, stop_at_loss=0)
SESSIONS = {
    "all":       dict(trade_start="00:00", trade_end="23:59"),
    "london_ny": dict(trade_start="07:00", trade_end="17:00"),
    "ny":        dict(trade_start="12:00", trade_end="18:00"),
    "london":    dict(trade_start="07:00", trade_end="12:00"),
    "asia":      dict(trade_start="00:00", trade_end="07:00"),
}
for v in SESSIONS.values():
    v.update(close_all_at_end=False, friday_cutoff="20:00", weekends=False)

# exits: (name, sl_atr_mult, rr, breakeven_at_r, trail_atr_mult, max_hold_bars)
EXITS = [
    ("1x1.5",        1.0, 1.5, 0.0, 0.0, 0),
    ("1.5x2",        1.5, 2.0, 0.0, 0.0, 0),
    ("2x2",          2.0, 2.0, 0.0, 0.0, 0),
    ("2x3",          2.0, 3.0, 0.0, 0.0, 0),
    ("2x2+BE",       2.0, 2.0, 0.5, 0.0, 0),
    ("trail",        1.5, 20.0, 1.0, 1.5, 0),
    ("1x1",          1.0, 1.0, 0.0, 0.0, 0),
    ("3x2",          3.0, 2.0, 0.0, 0.0, 0),
    ("1.5x2+BE",     1.5, 2.0, 0.5, 0.0, 0),
    ("trail-wide",   2.0, 20.0, 1.0, 2.5, 0),
    ("2x2 12-bar",   2.0, 2.0, 0.0, 0.0, 12),
]
TF_SEC = {"M1": 60, "M5": 300, "M15": 900}
TREND_TF = {"M1": 3600, "M5": 3600, "M15": 14400}     # higher timeframe used for the trend filter


# ------------------------------------------------------------------ data + common indicators
def prep(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    e = df.copy().reset_index(drop=True)
    sec, tsec = TF_SEC[tf], TREND_TF[tf]
    t = resample(e, tsec)
    t["tf"], t["ts"] = ema(t["close"], 50), ema(t["close"], 200)
    t["trend"] = np.where((t.close > t.tf) & (t.tf > t.ts), 1, np.where((t.close < t.tf) & (t.tf < t.ts), -1, 0))
    t["avail"] = t["time"] + pd.Timedelta(seconds=tsec)
    e["avail"] = e["time"] + pd.Timedelta(seconds=sec)
    e = pd.merge_asof(e.sort_values("avail"), t[["avail", "trend"]], on="avail", direction="backward")
    e["trend"] = e["trend"].fillna(0)
    e["atr"] = atr(e, 14)
    e["rsi"] = rsi(e["close"], 14)
    e["rsi2"] = rsi(e["close"], 2)
    e["ema200"] = ema(e["close"], 200)
    e["body"] = e["close"] - e["open"]
    e["date"] = e["time"].dt.date
    e["tod"] = e["time"].dt.hour * 60 + e["time"].dt.minute
    return e.drop(columns=["avail"])


def finish(e, long_, short_, warm=600):
    s = e.copy()
    s["signal"] = np.where(long_, 1, np.where(short_, -1, 0))
    s.loc[: warm, "signal"] = 0
    return s


# ------------------------------------------------------------------ strategy families
def f_pullback(e, raw, tf, lb):
    p = dict(base["strategy"], type="trend_pullback", pullback_lookback=lb, min_atr=0, max_atr=1e9,
             trend_ema_fast=50, trend_ema_slow=200)
    s = compute_signals(raw, resample(raw, TREND_TF[tf]), p, TF_SEC[tf], TREND_TF[tf])
    out = e.copy(); out["signal"] = s["signal"].to_numpy(); return out

def f_ema_cross(e, raw, tf, fast, slow, use_trend):
    a, b = ema(e.close, fast), ema(e.close, slow)
    up, dn = (a > b) & (a.shift() <= b.shift()), (a < b) & (a.shift() >= b.shift())
    if use_trend: up, dn = up & (e.trend == 1), dn & (e.trend == -1)
    return finish(e, up, dn)

def f_donchian(e, raw, tf, n, use_trend):
    hh, ll = e.high.shift().rolling(n).max(), e.low.shift().rolling(n).min()
    up, dn = (e.close > hh) & (e.close.shift() <= hh.shift()), (e.close < ll) & (e.close.shift() >= ll.shift())
    if use_trend: up, dn = up & (e.trend >= 0), dn & (e.trend <= 0)
    return finish(e, up, dn)

def f_orb(e, raw, tf, start_min, range_min):
    """Opening-range breakout: range of the first `range_min` minutes after start_min (UTC); first close
    outside it within the next 4 hours = signal (one per side per day)."""
    in_rng = (e.tod >= start_min) & (e.tod < start_min + range_min)
    g = e[in_rng].groupby("date").agg(rh=("high", "max"), rl=("low", "min"))
    m = e.join(g, on="date")
    window = (e.tod >= start_min + range_min) & (e.tod < start_min + range_min + 240)
    up = window & (m.close > m.rh); dn = window & (m.close < m.rl)
    up = up & (up.groupby(e.date).cumsum() == 1); dn = dn & (dn.groupby(e.date).cumsum() == 1)
    return finish(e, up.fillna(False), dn.fillna(False))

def f_asia_break(e, raw, tf, use_trend):
    rng = e.tod < 7 * 60
    g = e[rng].groupby("date").agg(rh=("high", "max"), rl=("low", "min"))
    m = e.join(g, on="date")
    window = (e.tod >= 7 * 60) & (e.tod < 12 * 60)
    up = window & (m.close > m.rh); dn = window & (m.close < m.rl)
    if use_trend: up, dn = up & (e.trend >= 0), dn & (e.trend <= 0)
    up = up & (up.groupby(e.date).cumsum() == 1); dn = dn & (dn.groupby(e.date).cumsum() == 1)
    return finish(e, up.fillna(False), dn.fillna(False))

def f_bb_revert(e, raw, tf, k, sideways_only):
    mid, sd = e.close.rolling(20).mean(), e.close.rolling(20).std()
    lo, hi = mid - k * sd, mid + k * sd
    side = (e.trend == 0) if sideways_only else True
    up = side & (e.low.shift() < lo.shift()) & (e.close > lo) & (e.body > 0) & (e.rsi < 40)
    dn = side & (e.high.shift() > hi.shift()) & (e.close < hi) & (e.body < 0) & (e.rsi > 60)
    return finish(e, up, dn)

def f_rsi2(e, raw, tf, lo, hi):
    up = (e.close > e.ema200) & (e.trend >= 0) & (e.rsi2 < lo)
    dn = (e.close < e.ema200) & (e.trend <= 0) & (e.rsi2 > hi)
    return finish(e, up, dn)

def f_momentum(e, raw, tf, k, use_trend):
    big = e.body.abs() >= k * e.atr.shift()
    up, dn = big & (e.body > 0), big & (e.body < 0)
    if use_trend: up, dn = up & (e.trend >= 0), dn & (e.trend <= 0)
    return finish(e, up, dn)

def f_fade(e, raw, tf, k):
    big = e.body.abs() >= k * e.atr.shift()
    return finish(e, big & (e.body < 0), big & (e.body > 0))

def f_inside_bar(e, raw, tf, use_trend):
    inside = (e.high.shift() <= e.high.shift(2)) & (e.low.shift() >= e.low.shift(2))
    up = inside & (e.close > e.high.shift(2)); dn = inside & (e.close < e.low.shift(2))
    if use_trend: up, dn = up & (e.trend >= 0), dn & (e.trend <= 0)
    return finish(e, up, dn)

def f_supertrend(e, raw, tf, n, mult):
    a = atr(e, n); hl2 = (e.high + e.low) / 2
    ub, lb = (hl2 + mult * a).to_numpy(), (hl2 - mult * a).to_numpy()
    c = e.close.to_numpy(); fu, fl = ub.copy(), lb.copy(); d = np.ones(len(c))
    for i in range(1, len(c)):
        fu[i] = ub[i] if (ub[i] < fu[i-1] or c[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = lb[i] if (lb[i] > fl[i-1] or c[i-1] < fl[i-1]) else fl[i-1]
        d[i] = 1 if c[i] > fu[i-1] else (-1 if c[i] < fl[i-1] else d[i-1])
    d = pd.Series(d)
    return finish(e, (d == 1) & (d.shift() == -1), (d == -1) & (d.shift() == 1))

def f_prevday(e, raw, tf, use_trend):
    daily = e.groupby("date").agg(dh=("high", "max"), dl=("low", "min"))
    prev = daily.shift(); m = e.join(prev, on="date")
    up = (m.close > m.dh) & (m.close.shift() <= m.dh); dn = (m.close < m.dl) & (m.close.shift() >= m.dl)
    if use_trend: up, dn = up & (e.trend >= 0), dn & (e.trend <= 0)
    up = up & (up.groupby(e.date).cumsum() == 1); dn = dn & (dn.groupby(e.date).cumsum() == 1)
    return finish(e, up.fillna(False), dn.fillna(False))

def f_macd(e, raw, tf, use_trend):
    macd = ema(e.close, 12) - ema(e.close, 26); sig = ema(macd, 9)
    up = (macd > sig) & (macd.shift() <= sig.shift()) & (macd < 0)
    dn = (macd < sig) & (macd.shift() >= sig.shift()) & (macd > 0)
    if use_trend: up, dn = up & (e.trend == 1), dn & (e.trend == -1)
    return finish(e, up, dn)


# ------------------------------------------------------------------ smart-money concepts (SMC) + Fibonacci
def swings(e, k=3):
    """Fractal swing points. A swing high at bar j is only KNOWN at bar j+k (no look-ahead)."""
    h, l = e.high.to_numpy(), e.low.to_numpy()
    n = len(h); sh = np.full(n, np.nan); sl = np.full(n, np.nan)   # value known from bar j+k onward
    for j in range(k, n - k):
        if h[j] == h[j - k:j + k + 1].max(): sh[j + k] = h[j]
        if l[j] == l[j - k:j + k + 1].min(): sl[j + k] = l[j]
    return pd.Series(sh).ffill().to_numpy(), pd.Series(sl).ffill().to_numpy()

def f_fvg(e, raw, tf, max_age, use_trend):
    """Fair value gap: 3-candle gap (low[i] > high[i-2] = bullish). Buy when price later dips back INTO the
    gap and that bar closes bullish (within max_age bars). Mirror for bearish gaps."""
    h, l, c, o = (e[x].to_numpy() for x in ("high", "low", "close", "open"))
    tr = e.trend.to_numpy(); n = len(c); up = np.zeros(n, bool); dn = np.zeros(n, bool)
    bulls, bears = [], []                  # (top, bottom, born)
    for i in range(2, n):
        if l[i] > h[i - 2]: bulls.append((l[i], h[i - 2], i))
        if h[i] < l[i - 2]: bears.append((l[i - 2], h[i], i))
        bulls = [g for g in bulls if i - g[2] <= max_age and l[i] > g[1]]   # drop old or fully filled gaps
        bears = [g for g in bears if i - g[2] <= max_age and h[i] < g[0]]
        if any(g[2] < i and l[i] <= g[0] for g in bulls) and c[i] > o[i] and (not use_trend or tr[i] >= 0):
            up[i] = True; bulls = [g for g in bulls if not l[i] <= g[0]]
        if any(g[2] < i and h[i] >= g[1] for g in bears) and c[i] < o[i] and (not use_trend or tr[i] <= 0):
            dn[i] = True; bears = [g for g in bears if not h[i] >= g[1]]
    return finish(e, pd.Series(up), pd.Series(dn))

def f_order_block(e, raw, tf, max_age, use_trend):
    """Order block: when a bar closes above the last confirmed swing high (break of structure), the last
    BEARISH candle before that move is the bullish order block. Buy when price returns into it and the bar
    closes bullish. Mirror for bearish."""
    h, l, c, o = (e[x].to_numpy() for x in ("high", "low", "close", "open"))
    sh, sl = swings(e); tr = e.trend.to_numpy(); n = len(c)
    up = np.zeros(n, bool); dn = np.zeros(n, bool); bull_ob = bear_ob = None
    for i in range(10, n):
        if not np.isnan(sh[i - 1]) and c[i] > sh[i - 1] and c[i - 1] <= sh[i - 1]:
            j = i - 1
            while j > i - 15 and c[j] >= o[j]: j -= 1
            bull_ob = (h[j], l[j], i)
        if not np.isnan(sl[i - 1]) and c[i] < sl[i - 1] and c[i - 1] >= sl[i - 1]:
            j = i - 1
            while j > i - 15 and c[j] <= o[j]: j -= 1
            bear_ob = (h[j], l[j], i)
        if bull_ob and i - bull_ob[2] > max_age: bull_ob = None
        if bear_ob and i - bear_ob[2] > max_age: bear_ob = None
        if bull_ob and i > bull_ob[2] and l[i] <= bull_ob[0] and c[i] > bull_ob[1] and c[i] > o[i] and (not use_trend or tr[i] >= 0):
            up[i] = True; bull_ob = None
        if bear_ob and i > bear_ob[2] and h[i] >= bear_ob[1] and c[i] < bear_ob[0] and c[i] < o[i] and (not use_trend or tr[i] <= 0):
            dn[i] = True; bear_ob = None
    return finish(e, pd.Series(up), pd.Series(dn))

def f_bos(e, raw, tf, use_trend):
    """Break of structure: close above the last confirmed swing high = buy (below swing low = sell)."""
    sh, sl = swings(e); c = e.close
    up = (c > sh) & (c.shift() <= pd.Series(sh).shift()); dn = (c < sl) & (c.shift() >= pd.Series(sl).shift())
    if use_trend: up, dn = up & (e.trend == 1), dn & (e.trend == -1)
    return finish(e, up.fillna(False), dn.fillna(False))

def f_sweep(e, raw, tf, use_trend):
    """Liquidity sweep / stop hunt: wick takes out the last swing low but the bar closes back above it
    (bullish) = buy. Mirror at swing highs."""
    sh, sl = swings(e)
    up = (e.low < sl) & (e.close > sl) & (e.body > 0)
    dn = (e.high > sh) & (e.close < sh) & (e.body < 0)
    if use_trend: up, dn = up & (e.trend >= 0), dn & (e.trend <= 0)
    return finish(e, up.fillna(False), dn.fillna(False))

def f_fib(e, raw, tf, lo_f, hi_f):
    """Fibonacci pullback in trend: up-leg from the last swing low to the last swing high; buy when price
    retraces into the lo_f..hi_f zone (e.g. 50-61.8%) and the bar closes bullish. Mirror in a downtrend."""
    sh, sl = swings(e); c, l, h = e.close.to_numpy(), e.low.to_numpy(), e.high.to_numpy()
    body = e.body.to_numpy(); tr = e.trend.to_numpy(); n = len(c)
    up = np.zeros(n, bool); dn = np.zeros(n, bool)
    for i in range(10, n):
        H, L = sh[i], sl[i]
        if np.isnan(H) or np.isnan(L) or H <= L: continue
        leg = H - L
        if tr[i] == 1:
            z_top, z_bot = H - lo_f * leg, H - hi_f * leg
            if l[i] <= z_top and c[i] >= z_bot and body[i] > 0 and c[i] < H: up[i] = True
        elif tr[i] == -1:
            z_bot, z_top = L + lo_f * leg, L + hi_f * leg
            if h[i] >= z_bot and c[i] <= z_top and body[i] < 0 and c[i] > L: dn[i] = True
    up = pd.Series(up); dn = pd.Series(dn)
    return finish(e, up & ~up.shift(fill_value=False), dn & ~dn.shift(fill_value=False))   # first bar of each touch


def trend_lines(e, k=5, max_span=300):
    """Trend lines from the last two CONFIRMED swing points (a pivot at bar j is known at bar j+k - no look-ahead).
    Falling line: through two swing highs where the newer one is lower. Rising line: two swing lows, newer one higher.
    Returns each line's value projected to every bar (NaN when there is no valid line)."""
    h, l = e.high.to_numpy(), e.low.to_numpy(); n = len(h)
    down = np.full(n, np.nan); up = np.full(n, np.nan)
    hi_piv, lo_piv = [], []
    for i in range(n):
        j = i - k                                    # pivot candidate that just became confirmed
        if j >= k:
            if h[j] == h[j - k:i + 1].max(): hi_piv.append(j)
            if l[j] == l[j - k:i + 1].min(): lo_piv.append(j)
        if len(hi_piv) >= 2:
            j1, j2 = hi_piv[-2], hi_piv[-1]
            if h[j2] < h[j1] and i - j1 <= max_span:
                down[i] = h[j2] + (h[j2] - h[j1]) / (j2 - j1) * (i - j2)
        if len(lo_piv) >= 2:
            j1, j2 = lo_piv[-2], lo_piv[-1]
            if l[j2] > l[j1] and i - j1 <= max_span:
                up[i] = l[j2] + (l[j2] - l[j1]) / (j2 - j1) * (i - j2)
    return pd.Series(down, index=e.index), pd.Series(up, index=e.index)

def f_tl_break(e, raw, tf, k, use_trend):
    """Trend-line break: close crosses ABOVE a falling trend line = buy; close crosses BELOW a rising line = sell."""
    down, up = trend_lines(e, k); c = e.close
    buy = (c > down) & (c.shift() <= down.shift()) & (e.body > 0)
    sell = (c < up) & (c.shift() >= up.shift()) & (e.body < 0)
    if use_trend: buy, sell = buy & (e.trend >= 0), sell & (e.trend <= 0)
    return finish(e, buy.fillna(False), sell.fillna(False))

def f_tl_bounce(e, raw, tf, k, use_trend):
    """Trend-line bounce: price dips to a RISING line (low within 0.2 ATR of it) and closes back above it, bullish = buy;
    mirror at a falling line = sell."""
    down, up = trend_lines(e, k); tol = 0.2 * e.atr
    buy = (e.low <= up + tol) & (e.close > up) & (e.body > 0)
    sell = (e.high >= down - tol) & (e.close < down) & (e.body < 0)
    if use_trend: buy, sell = buy & (e.trend >= 0), sell & (e.trend <= 0)
    return finish(e, buy.fillna(False), sell.fillna(False))


import world_setups as ws
f_engulf = ws.make_engulf(swings)
f_silver_bullet = ws.make_silver_bullet(f_fvg)

FAMILIES = [  # (family, function, list of param tuples, timeframes)
    ("Trend pullback",     f_pullback,   [(3,), (6,)],                                  ("M1", "M5", "M15")),
    ("EMA cross",          f_ema_cross,  [(9, 21, True), (20, 50, True), (9, 21, False)], ("M1", "M5", "M15")),
    ("Donchian breakout",  f_donchian,   [(10, True), (20, True), (55, True), (20, False)], ("M5", "M15")),
    ("London open ORB",    f_orb,        [(7 * 60, 30), (7 * 60, 60)],                  ("M5", "M15")),
    ("New York open ORB",  f_orb,        [(13 * 60 + 30, 30), (14 * 60 + 30, 30)],      ("M5", "M15")),
    ("Asia range break",   f_asia_break, [(True,), (False,)],                           ("M5", "M15")),
    ("Bollinger bounce",   f_bb_revert,  [(2.0, False), (2.5, False), (2.0, True)],     ("M1", "M5", "M15")),
    ("RSI-2 dip in trend", f_rsi2,       [(10, 90), (5, 95)],                           ("M5", "M15")),
    ("Momentum candle",    f_momentum,   [(1.0, True), (1.5, True), (2.0, True), (1.5, False)], ("M1", "M5", "M15")),
    ("Fade big candle",    f_fade,       [(1.5,), (2.0,), (3.0,)],                      ("M1", "M5", "M15")),
    ("Inside-bar break",   f_inside_bar, [(True,), (False,)],                           ("M5", "M15")),
    ("Supertrend flip",    f_supertrend, [(10, 3.0), (10, 2.0), (20, 4.0)],             ("M5", "M15")),
    ("Prev-day high/low",  f_prevday,    [(True,), (False,)],                           ("M5", "M15")),
    ("MACD cross",         f_macd,       [(True,)],                                     ("M5", "M15")),
    ("SMC fair value gap", f_fvg,        [(30, True), (30, False), (100, True)],         ("M1", "M5", "M15")),
    ("SMC order block",    f_order_block,[(50, True), (50, False), (150, True)],         ("M1", "M5", "M15")),
    ("SMC break of structure", f_bos,    [(True,), (False,)],                           ("M1", "M5", "M15")),
    ("SMC liquidity sweep",f_sweep,      [(True,), (False,)],                           ("M1", "M5", "M15")),
    ("Trend-line break",   f_tl_break,   [(3, True), (5, True), (10, True), (5, False)],  ("M1", "M5", "M15")),
    ("Trend-line bounce",  f_tl_bounce,  [(3, True), (5, True), (10, True), (5, False)],  ("M1", "M5", "M15")),
    ("TTM squeeze",        ws.f_squeeze,  [(True,), (False,)],                          ("M1", "M5", "M15")),
    ("Ichimoku TK cross",  ws.f_ichimoku, [(True,), (False,)],                          ("M5", "M15")),
    ("Heikin-Ashi flip",   ws.f_heikin,   [(True,), (False,)],                          ("M1", "M5", "M15")),
    ("Stochastic 14-3",    ws.f_stoch,    [(True,), (False,)],                          ("M1", "M5", "M15")),
    ("ADX/DMI cross",      ws.f_adx,      [(25, True), (20, False)],                    ("M5", "M15")),
    ("NR7 breakout",       ws.f_nr7,      [(True,), (False,)],                          ("M5", "M15")),
    ("Parabolic SAR",      ws.f_psar,     [(True,), (False,)],                          ("M5", "M15")),
    ("Floor pivots",       ws.f_pivots,   [("bounce",), ("break",)],                    ("M5", "M15")),
    ("CCI 20",             ws.f_cci,      [(True,), (False,)],                          ("M5", "M15")),
    ("Engulfing at swing", f_engulf,      [(True,), (False,)],                          ("M1", "M5", "M15")),
    ("Pin bar",            ws.f_pinbar,   [(True,), (False,)],                          ("M1", "M5", "M15")),
    ("EMA ribbon pullback",ws.f_ribbon,   [()],                                         ("M1", "M5", "M15")),
    ("Connors 3-bar dip",  ws.f_connors3, [()],                                         ("M5", "M15")),
    ("ICT Silver Bullet",  f_silver_bullet, [(True,), (False,)],                        ("M1", "M5")),
    ("Fibonacci pullback", f_fib,        [(0.5, 0.618), (0.382, 0.618), (0.618, 0.786)], ("M5", "M15")),
]


# ------------------------------------------------------------------ evaluation
def trading_days(d0, d1):
    return max(1.0, np.busday_count(pd.Timestamp(d0).date(), pd.Timestamp(d1).date()))

def stats(tr: pd.DataFrame, d0, d1) -> dict:
    days = trading_days(d0, d1)
    if tr.empty:
        return dict(per_day=0.0, trades_day=0.0, win=0.0, pf=0.0, worst_day=0.0, max_dd=0.0)
    daily = tr.groupby(pd.to_datetime(tr.exit_time).dt.date).pnl.sum()
    eq = tr.pnl.cumsum()
    gw, gl = tr.pnl[tr.pnl > 0].sum(), -tr.pnl[tr.pnl <= 0].sum()
    return dict(per_day=round(tr.pnl.sum() / days, 3), trades_day=round(len(tr) / days, 2),
                win=round((tr.pnl > 0).mean() * 100, 1), pf=round(gw / gl, 2) if gl else 99.0,
                worst_day=round(daily.min(), 2), max_dd=round((eq - eq.cummax()).min(), 2))


def main():
    data = {"M1": load_csv("data/XAUUSDm_M1.csv"), "M5": load_csv("data/XAUUSDm_M5_long.csv"),
            "M15": load_csv("data/XAUUSDm_M15_long.csv")}
    prepped = {tf: prep(df, tf) for tf, df in data.items()}
    done = set()
    rows = []
    if os.path.exists(OUT):                               # resume after an interruption
        old = pd.read_csv(OUT); rows = old.to_dict("records"); done = set(old.run_id)
    t_start, n = time.time(), 0
    for fam, fn, plist, tfs in FAMILIES:
        for tf in tfs:
            e, raw = prepped[tf], data[tf]
            cut_time = e.time.iloc[int(len(e) * 0.6)]
            for prm in plist:
                try:
                    sig = fn(e, raw, tf, *prm)
                except Exception as ex:
                    print("signal error", fam, tf, prm, ex, flush=True); continue
                for (xname, slm, rr, be, trail, hold), (sname, sess) in itertools.product(EXITS, SESSIONS.items()):
                    rid = f"{fam}|{tf}|{prm}|{xname}|{sname}"
                    if rid in done: continue
                    cfg = copy.deepcopy(base)
                    cfg["symbol"].update(entry_timeframe=tf, trend_timeframe="H1" if TREND_TF[tf] == 3600 else "H4")
                    cfg["strategy"].update(sl_atr_mult=slm, rr=rr)
                    cfg["risk"].update(breakeven_at_r=be, trail_atr_mult=trail, max_hold_minutes=hold * TF_SEC[tf] // 60)
                    cfg["session"].update(sess)
                    try:
                        tr, _ = run(cfg, sig, sig)
                    except Exception as ex:
                        print("run error", rid, ex, flush=True); continue
                    row = dict(run_id=rid, family=fam, tf=tf, params=str(prm), exit=xname, session=sname,
                               data_from=str(e.time.iloc[0].date()), data_to=str(e.time.iloc[-1].date()))
                    if not tr.empty:
                        tr["exit_time"] = pd.to_datetime(tr.exit_time)
                    for part, sel, d0, d1 in (("tune", lambda x: x.time < cut_time, e.time.iloc[0], cut_time),
                                              ("test", lambda x: x.time >= cut_time, cut_time, e.time.iloc[-1])):
                        sub = tr[sel(tr)] if not tr.empty else tr
                        for k, v in stats(sub, d0, d1).items():
                            row[f"{part}_{k}"] = v
                    row.update({f"all_{k}": v for k, v in stats(tr, e.time.iloc[0], e.time.iloc[-1]).items()})
                    cuts = [e.time.iloc[0], e.time.iloc[len(e) // 3], e.time.iloc[2 * len(e) // 3], e.time.iloc[-1]]
                    thirds = []
                    for a, b in zip(cuts, cuts[1:]):
                        sub = tr[(tr.time >= a) & (tr.time < b)] if not tr.empty else tr
                        thirds.append(stats(sub, a, b)["per_day"])
                    row["thirds"] = "/".join(f"{x:+.2f}" for x in thirds)
                    row["thirds_positive"] = sum(x > 0 for x in thirds)
                    rows.append(row); n += 1
                    if row["tune_per_day"] > 0 and row["test_per_day"] > 0 and not tr.empty:
                        tr.to_csv(os.path.join(TR_DIR, f"{len(rows):04d}.csv"), index=False)
                        row["trades_file"] = f"{len(rows):04d}.csv"
                    if n % 25 == 0:
                        pd.DataFrame(rows).to_csv(OUT, index=False)
                        print(f"{n} runs, {time.time() - t_start:.0f}s, last: {rid}", flush=True)
    df = pd.DataFrame(rows); df.to_csv(OUT, index=False)
    both = df[(df.tune_per_day > 0) & (df.test_per_day > 0)]
    print(f"\nDONE: {len(df)} runs in {time.time() - t_start:.0f}s; profitable in BOTH tune and test: {len(both)}")
    print(both.sort_values("test_per_day", ascending=False).head(40)[
        ["family", "tf", "params", "exit", "session", "tune_per_day", "test_per_day", "test_trades_day",
         "test_win", "test_pf", "test_worst_day", "all_max_dd"]].to_string(index=False))


if __name__ == "__main__":
    main()

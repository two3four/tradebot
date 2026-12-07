"""EMA trend + pullback scalping logic. Pure pandas, shared by the live bot and the backtester.

Long setup (short is the mirror image):
  1. Trend (last CLOSED higher-timeframe bar): close > EMA50 > EMA200.
  2. Entry timeframe: EMA9 > EMA21.
  3. Pullback: within the last N bars price dipped to/below EMA9, but no bar closed below EMA21.
  4. Trigger: the signal bar closes bullish, above EMA9 and above the previous close.
  5. RSI between rsi_long_min and rsi_long_max; ATR inside [min_atr, max_atr].
Stop = ATR * sl_atr_mult, target = stop * rr.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def rsi(close: pd.Series, n: int) -> pd.Series:
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def atr(df: pd.DataFrame, n: int) -> pd.Series:
    prev = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"],
                    (df["high"] - prev).abs(),
                    (df["low"] - prev).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


STRATEGY_NAMES = {"trend_pullback": "Trend pullback", "range_reversion": "Range bounce",
                  "breakout": "Breakout", "every_bar": "Every minute"}


def compute_signals(entry: pd.DataFrame, trend: pd.DataFrame, p: dict,
                    entry_tf_sec: int, trend_tf_sec: int) -> pd.DataFrame:
    """entry/trend: DataFrames with columns time (datetime, bar OPEN time), open, high, low, close.

    Returns a copy of `entry` with added columns: signal (1 long, -1 short, 0 none), atr, trend.
    A signal on row i is known at that bar's close and should be traded at the next bar's open.
    p["type"] picks the strategy: trend_pullback (default), range_reversion or breakout.
    """
    kind = p.get("type", "trend_pullback")
    if kind == "range_reversion":
        return _range_reversion(entry, trend, p, entry_tf_sec, trend_tf_sec)
    if kind == "breakout":
        return _breakout(entry, trend, p, entry_tf_sec, trend_tf_sec)
    if kind == "every_bar":
        return _every_bar(entry, trend, p, entry_tf_sec, trend_tf_sec)
    if kind == "fade_candle":
        return _fade_candle(entry, trend, p, entry_tf_sec, trend_tf_sec)
    if kind == "inside_bar":
        return _inside_bar(entry, trend, p, entry_tf_sec, trend_tf_sec)
    if kind == "fib_pullback":
        return _fib_pullback(entry, trend, p, entry_tf_sec, trend_tf_sec)
    return _trend_pullback(entry, trend, p, entry_tf_sec, trend_tf_sec)


def _with_trend(entry, trend, p, entry_tf_sec, trend_tf_sec) -> pd.DataFrame:
    """Entry bars with the last CLOSED higher-timeframe trend (1 up, -1 down, 0 sideways) attached."""
    e = entry.copy().reset_index(drop=True)
    t = trend.copy().reset_index(drop=True)
    t["t_fast"] = ema(t["close"], p["trend_ema_fast"])
    t["t_slow"] = ema(t["close"], p["trend_ema_slow"])
    t["trend"] = np.where((t["close"] > t["t_fast"]) & (t["t_fast"] > t["t_slow"]), 1,
                          np.where((t["close"] < t["t_fast"]) & (t["t_fast"] < t["t_slow"]), -1, 0))
    t["avail"] = t["time"] + pd.Timedelta(seconds=trend_tf_sec)
    e["avail"] = e["time"] + pd.Timedelta(seconds=entry_tf_sec)
    e = pd.merge_asof(e.sort_values("avail"), t[["avail", "trend"]].sort_values("avail"),
                      on="avail", direction="backward")
    e["trend"] = e["trend"].fillna(0)
    e["rsi"] = rsi(e["close"], p["rsi_period"])
    e["atr"] = atr(e, p["atr_period"])
    e["e_fast"] = ema(e["close"], p.get("entry_ema_fast", 9))
    e["e_slow"] = ema(e["close"], p.get("entry_ema_slow", 21))
    return e


def _finish(e: pd.DataFrame, long_, short_, p: dict, warm: int) -> pd.DataFrame:
    vol_ok = (e["atr"] >= p["min_atr"]) & (e["atr"] <= p["max_atr"])
    e["signal"] = np.where(long_ & vol_ok, 1, np.where(short_ & vol_ok, -1, 0))
    e.loc[: max(warm, p["atr_period"], p["rsi_period"]) * 3 - 1, "signal"] = 0
    return e.drop(columns=["avail"])


def _range_reversion(entry, trend, p, entry_tf_sec, trend_tf_sec) -> pd.DataFrame:
    """Range bounce: in a SIDEWAYS market, buy when price pokes below the lower Bollinger band and
    closes back inside (bullish bar, RSI low); sell the mirror at the upper band."""
    e = _with_trend(entry, trend, p, entry_tf_sec, trend_tf_sec)
    n, k = p.get("bb_period", 20), p.get("bb_std", 2.0)
    mid = e["close"].rolling(n).mean()
    sd = e["close"].rolling(n).std()
    lo, hi = mid - k * sd, mid + k * sd
    sideways = (e["trend"] == 0) if p.get("only_when_sideways", True) else True
    long_ = (sideways & (e["low"].shift() < lo.shift()) & (e["close"] > lo) & (e["close"] > e["open"])
             & (e["rsi"] < p.get("rsi_buy_below", 40)))
    short_ = (sideways & (e["high"].shift() > hi.shift()) & (e["close"] < hi) & (e["close"] < e["open"])
              & (e["rsi"] > p.get("rsi_sell_above", 60)))
    return _finish(e, long_, short_, p, n)


def _breakout(entry, trend, p, entry_tf_sec, trend_tf_sec) -> pd.DataFrame:
    """Breakout: price closes beyond the highest high / lowest low of the previous N bars with a
    strong bar (body >= body_atr_min x ATR). Never trades against the higher-timeframe trend."""
    e = _with_trend(entry, trend, p, entry_tf_sec, trend_tf_sec)
    n = p.get("breakout_bars", 20)
    hh = e["high"].shift().rolling(n).max()
    ll = e["low"].shift().rolling(n).min()
    strong = (e["close"] - e["open"]).abs() >= p.get("body_atr_min", 0.5) * e["atr"]
    long_ = (e["close"] > hh) & strong & (e["close"] > e["open"]) & (e["trend"] >= 0)
    short_ = (e["close"] < ll) & strong & (e["close"] < e["open"]) & (e["trend"] <= 0)
    return _finish(e, long_, short_, p, n)


def _every_bar(entry, trend, p, entry_tf_sec, trend_tf_sec) -> pd.DataFrame:
    """Every closed bar is a signal: BUY when the fast entry EMA is above the slow one, else SELL.
    No filter at all - it exists to trade constantly (demo watching). Backtests: spread eats it."""
    e = _with_trend(entry, trend, p, entry_tf_sec, trend_tf_sec)
    long_ = e["e_fast"] >= e["e_slow"]
    short_ = ~long_
    if p.get("trend_filter", False):   # only trade in the direction of the higher-timeframe trend
        long_, short_ = long_ & (e["trend"] == 1), short_ & (e["trend"] == -1)
    return _finish(e, long_, short_, p, p.get("entry_ema_slow", 21))


def _fade_candle(entry, trend, p, entry_tf_sec, trend_tf_sec) -> pd.DataFrame:
    """Fade a big candle (bot #7): when a bar's body is >= big_candle_atr x the PREVIOUS bar's ATR,
    trade the opposite way (big red bar -> BUY, big green bar -> SELL), expecting a snap-back."""
    e = _with_trend(entry, trend, p, entry_tf_sec, trend_tf_sec)
    body = e["close"] - e["open"]
    big = body.abs() >= p.get("big_candle_atr", 2.0) * e["atr"].shift()
    return _finish(e, big & (body < 0), big & (body > 0), p, 20)


def _inside_bar(entry, trend, p, entry_tf_sec, trend_tf_sec) -> pd.DataFrame:
    """Inside-bar break (bot #8): the previous bar sat inside the bar before it; BUY when this bar
    closes above that mother bar's high, SELL when it closes below its low."""
    e = _with_trend(entry, trend, p, entry_tf_sec, trend_tf_sec)
    inside = (e["high"].shift() <= e["high"].shift(2)) & (e["low"].shift() >= e["low"].shift(2))
    long_ = inside & (e["close"] > e["high"].shift(2))
    short_ = inside & (e["close"] < e["low"].shift(2))
    if p.get("trend_filter", False):
        long_, short_ = long_ & (e["trend"] >= 0), short_ & (e["trend"] <= 0)
    return _finish(e, long_, short_, p, 20)


def _fib_pullback(entry, trend, p, entry_tf_sec, trend_tf_sec) -> pd.DataFrame:
    """Fibonacci pullback (bot #11), same rules as the research test (fibtl.py, best 1-min setting).

    Swing = last confirmed swing low -> swing high (BUY setups) or high -> low (SELL setups). A swing point needs
    `fib_pivot` bars on each side, so it is only known that many bars later (no look-ahead). The swing must be at
    least `fib_leg_atr` x ATR. Signal when a bar reaches the `fib_deep` retracement (61.8%), closes back beyond
    `fib_close` (50%) and closes in the trend direction. Stop just past `fib_stop` (100% = the swing start,
    + 0.1 ATR); target at the `fib_target` extension (-27.2%). Each swing gives at most one signal and is dropped
    if a bar closes beyond the stop level.
    Adds columns sl_price / tp_price: the bot and the backtest use these instead of ATR multiples."""
    e = _with_trend(entry, trend, p, entry_tf_sec, trend_tf_sec)
    n = int(p.get("fib_pivot", 5)); legk = float(p.get("fib_leg_atr", 5.0))
    deep, clo = float(p.get("fib_deep", 0.618)), float(p.get("fib_close", 0.5))
    stopf, tpf = float(p.get("fib_stop", 1.0)), float(p.get("fib_target", -0.272))
    h, l, c, o, a = (e[k].to_numpy(float) for k in ("high", "low", "close", "open", "atr"))
    N = len(e)
    ph = h == e["high"].rolling(2 * n + 1, center=True).max().to_numpy()
    pl = l == e["low"].rolling(2 * n + 1, center=True).min().to_numpy()
    sig = np.zeros(N, int); slp = np.full(N, np.nan); tpp = np.full(N, np.nan)
    hI = lI = -1; used = set()
    for t in range(2 * n, N):
        k = t - n
        if ph[k]: hI = k
        if pl[k]: lI = k
        if hI < 0 or lI < 0 or (lI, hI) in used:
            continue
        d = 1 if lI < hI else -1
        s0, s1 = (l[lI], h[hI]) if d == 1 else (h[hI], l[lI])
        leg = abs(s1 - s0)
        if leg < legk * a[t]:
            continue
        lvl = lambda f: s1 - d * f * leg
        if (c[t] - lvl(stopf)) * d <= 0:
            used.add((lI, hI)); continue
        touched = l[t] <= lvl(deep) if d == 1 else h[t] >= lvl(deep)
        if touched and (c[t] - lvl(clo)) * d > 0 and (c[t] - o[t]) * d > 0:
            sl, tp = lvl(stopf) - d * 0.1 * a[t], lvl(tpf)
            if (tp - c[t]) * d > 0.3 * a[t] and (c[t] - sl) * d > 0.3 * a[t]:
                sig[t], slp[t], tpp[t] = d, sl, tp
                used.add((lI, hI))
    e["sl_price"], e["tp_price"] = slp, tpp
    e = _finish(e, pd.Series(sig == 1), pd.Series(sig == -1), p, 3 * n)
    e.loc[e["signal"] == 0, ["sl_price", "tp_price"]] = np.nan
    return e


def _trend_pullback(entry: pd.DataFrame, trend: pd.DataFrame, p: dict,
                    entry_tf_sec: int, trend_tf_sec: int) -> pd.DataFrame:
    e = entry.copy().reset_index(drop=True)
    t = trend.copy().reset_index(drop=True)

    # --- higher-timeframe trend, aligned without look-ahead ---
    t["t_fast"] = ema(t["close"], p["trend_ema_fast"])
    t["t_slow"] = ema(t["close"], p["trend_ema_slow"])
    t["trend"] = np.where((t["close"] > t["t_fast"]) & (t["t_fast"] > t["t_slow"]), 1,
                          np.where((t["close"] < t["t_fast"]) & (t["t_fast"] < t["t_slow"]), -1, 0))
    t["avail"] = t["time"] + pd.Timedelta(seconds=trend_tf_sec)   # trend bar is known once closed
    e["avail"] = e["time"] + pd.Timedelta(seconds=entry_tf_sec)
    e = pd.merge_asof(e.sort_values("avail"), t[["avail", "trend"]].sort_values("avail"),
                      on="avail", direction="backward")
    e["trend"] = e["trend"].fillna(0)

    # --- entry timeframe indicators ---
    e["e_fast"] = ema(e["close"], p["entry_ema_fast"])
    e["e_slow"] = ema(e["close"], p["entry_ema_slow"])
    e["rsi"] = rsi(e["close"], p["rsi_period"])
    e["atr"] = atr(e, p["atr_period"])
    lb = p["pullback_lookback"]

    touched_long = (e["low"] - e["e_fast"]).rolling(lb).min() <= 0
    held_long = (e["close"] - e["e_slow"]).rolling(lb).min() > 0
    trig_long = (e["close"] > e["open"]) & (e["close"] > e["e_fast"]) & (e["close"] > e["close"].shift())

    touched_short = (e["high"] - e["e_fast"]).rolling(lb).max() >= 0
    held_short = (e["close"] - e["e_slow"]).rolling(lb).max() < 0
    trig_short = (e["close"] < e["open"]) & (e["close"] < e["e_fast"]) & (e["close"] < e["close"].shift())

    vol_ok = (e["atr"] >= p["min_atr"]) & (e["atr"] <= p["max_atr"])

    long_ = ((e["trend"] == 1) & (e["e_fast"] > e["e_slow"]) & touched_long & held_long & trig_long
             & e["rsi"].between(p["rsi_long_min"], p["rsi_long_max"]) & vol_ok)
    short_ = ((e["trend"] == -1) & (e["e_fast"] < e["e_slow"]) & touched_short & held_short & trig_short
              & e["rsi"].between(p["rsi_short_min"], p["rsi_short_max"]) & vol_ok)

    e["signal"] = np.where(long_, 1, np.where(short_, -1, 0))
    warmup = max(p["entry_ema_slow"], p["atr_period"], p["rsi_period"]) * 3
    e.loc[: warmup - 1, "signal"] = 0
    return e.drop(columns=["avail"])

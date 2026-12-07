"""Bot #10 signal: gold micro-pullback, evaluated every second from live ticks (same rules as seconds_lab.py).

BUY  when the 60-second EMA is above the 300-second EMA (micro up-trend), price has dipped below the 15-second
     EMA, and the last 10 seconds of ticks lean up (imbalance > th). SELL is the mirror image.
Filters: spread no wider than 1.2x the last hour's median; 1-minute ATR between 0.7x and 1.5x its 4-hour average.
Exit: stop and target both 2 x the 1-minute ATR (set at the broker). Tick test: +$16.50/day at 0.01 lot with
$0.03 slippage over 15 days, worst day -$81 - short test, demo only.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def per_second(ticks: pd.DataFrame) -> pd.DataFrame:
    """Per-second bid / spread / up-tick / down-tick counts from a tick frame (time_msc, bid, ask)."""
    t = ticks[ticks.ask > ticks.bid].copy()
    t["s"] = (t.time_msc // 1000).astype(np.int64)
    d = np.sign(np.diff(t.bid.to_numpy(), prepend=t.bid.iloc[0]))
    t["up"], t["dn"] = d > 0, d < 0
    g = t.groupby("s")
    idx = np.arange(t.s.iloc[0], t.s.iloc[-1] + 1)
    out = pd.DataFrame({"bid": g.bid.last(), "ask": g.ask.last(), "up": g.up.sum(), "dn": g.dn.sum()}).reindex(idx)
    out[["bid", "ask"]] = out[["bid", "ask"]].ffill()
    out[["up", "dn"]] = out[["up", "dn"]].fillna(0)
    return out


def atr_minutes(m1: pd.DataFrame, n: int = 14, reg: int = 240) -> tuple[float, float]:
    """ATR of CLOSED 1-minute bars, and that ATR divided by its 4-hour average (volatility regime)."""
    h, l, c = m1["high"], m1["low"], m1["close"]
    tr = np.maximum(h - l, np.maximum((h - c.shift()).abs(), (l - c.shift()).abs()))
    atr = tr.rolling(n).mean()
    return float(atr.iloc[-1]), float(atr.iloc[-1] / atr.rolling(reg).mean().iloc[-1])


def signal(sec: pd.DataFrame, atr: float, atr_reg: float, p: dict) -> tuple[int, str]:
    """(direction, explanation) for the latest second. sec = per_second() over the last hour."""
    if len(sec) < 900 or not np.isfinite(atr) or atr <= 0:
        return 0, "warming up (needs 15 minutes of ticks)"
    bid = sec.bid
    e15, e60, e300 = (bid.ewm(span=w, adjust=False).mean().iloc[-1] for w in (15, 60, 300))
    u, d = sec.up.iloc[-10:].sum(), sec.dn.iloc[-10:].sum()
    imb = (u - d) / max(u + d, 1)
    spread = (sec.ask - sec.bid)
    spread_ok = spread.iloc[-1] <= spread.median() * p.get("spread_vs_median", 1.2)
    lo, hi = p.get("atr_reg_min", 0.7), p.get("atr_reg_max", 1.5)
    px, th = bid.iloc[-1], p.get("imbalance", 0.2)
    if not spread_ok:
        return 0, f"spread {spread.iloc[-1]:.2f} wider than normal ({spread.median():.2f})"
    if not lo < atr_reg < hi:
        return 0, f"volatility {'too low' if atr_reg <= lo else 'too high'} ({atr_reg:.2f}x normal)"
    if e60 > e300 and px < e15 and imb > th:
        return 1, f"micro up-trend, dip under 15s EMA, ticks turning up ({imb:+.2f})"
    if e60 < e300 and px > e15 and imb < -th:
        return -1, f"micro down-trend, pop over 15s EMA, ticks turning down ({imb:+.2f})"
    trend = "up" if e60 > e300 else "down"
    return 0, f"micro trend {trend} - waiting for a pullback with ticks turning back ({imb:+.2f})"

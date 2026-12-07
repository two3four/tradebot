"""Well-known setups from around the world, as signal functions in the same style as gold_research.py.
gold_research.py imports these (from world_setups import *) and lists them in FAMILIES."""
import numpy as np
import pandas as pd
from strategy import ema, atr


def _finish(e, long_, short_, warm=600):
    s = e.copy()
    s["signal"] = np.where(long_, 1, np.where(short_, -1, 0))
    s.loc[: warm, "signal"] = 0
    return s


def _tf(up, dn, e, use_trend, strict=False):
    if use_trend:
        if strict:
            return up & (e.trend == 1), dn & (e.trend == -1)
        return up & (e.trend >= 0), dn & (e.trend <= 0)
    return up, dn


def f_squeeze(e, raw, tf, use_trend):
    """TTM squeeze (John Carter, US): Bollinger bands inside Keltner channels = squeeze; on the first bar after
    it releases, trade the side of the 20-SMA the close is on."""
    mid = e.close.rolling(20).mean(); sd = e.close.rolling(20).std(); a = atr(e, 20)
    sq = ((mid + 2 * sd) < (mid + 1.5 * a)) & ((mid - 2 * sd) > (mid - 1.5 * a))
    rel = sq.shift().fillna(False).astype(bool) & ~sq
    mom = e.close - mid
    up, dn = _tf(rel & (mom > 0) & (e.body > 0), rel & (mom < 0) & (e.body < 0), e, use_trend)
    return _finish(e, up, dn)


def f_ichimoku(e, raw, tf, use_trend):
    """Ichimoku (Japan): Tenkan crosses Kijun while price is above (buy) / below (sell) the cloud."""
    mid = lambda n: (e.high.rolling(n).max() + e.low.rolling(n).min()) / 2
    tk, kj = mid(9), mid(26)
    sa, sb = ((tk + kj) / 2).shift(26), mid(52).shift(26)
    top, bot = np.maximum(sa, sb), np.minimum(sa, sb)
    up = (tk > kj) & (tk.shift() <= kj.shift()) & (e.close > top)
    dn = (tk < kj) & (tk.shift() >= kj.shift()) & (e.close < bot)
    up, dn = _tf(up.fillna(False), dn.fillna(False), e, use_trend)
    return _finish(e, up, dn)


def f_heikin(e, raw, tf, use_trend):
    """Heikin-Ashi (Japan): flip to a strong candle with no wick on the wrong side after 2 opposite candles."""
    hc = ((e.open + e.high + e.low + e.close) / 4).to_numpy()
    o, c = e.open.to_numpy(), e.close.to_numpy()
    ho = np.empty(len(hc)); ho[0] = (o[0] + c[0]) / 2
    for i in range(1, len(ho)):
        ho[i] = (ho[i - 1] + hc[i - 1]) / 2
    ho, hc = pd.Series(ho, index=e.index), pd.Series(hc, index=e.index)
    hh = np.maximum(e.high, np.maximum(ho, hc)); hl = np.minimum(e.low, np.minimum(ho, hc))
    green, red = hc > ho, hc < ho
    up = green & (hl >= np.minimum(ho, hc) - 1e-9) & red.shift(fill_value=False) & red.shift(2, fill_value=False)
    dn = red & (hh <= np.maximum(ho, hc) + 1e-9) & green.shift(fill_value=False) & green.shift(2, fill_value=False)
    up, dn = _tf(up, dn, e, use_trend)
    return _finish(e, up, dn)


def f_stoch(e, raw, tf, use_trend):
    """Stochastic 14,3 (George Lane): %K crosses above %D below 20 = buy; crosses below above 80 = sell."""
    ll, hh = e.low.rolling(14).min(), e.high.rolling(14).max()
    k = 100 * (e.close - ll) / (hh - ll).replace(0, np.nan); d = k.rolling(3).mean()
    up = (k > d) & (k.shift() <= d.shift()) & (d < 20); dn = (k < d) & (k.shift() >= d.shift()) & (d > 80)
    up, dn = _tf(up.fillna(False), dn.fillna(False), e, use_trend)
    return _finish(e, up, dn)


def f_adx(e, raw, tf, adx_min, use_trend):
    """ADX/DMI (Welles Wilder): +DI crosses above -DI while ADX >= adx_min = buy (mirror = sell)."""
    up_m, dn_m = e.high.diff(), -e.low.diff()
    pdm = np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0); mdm = np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0)
    tr = pd.concat([e.high - e.low, (e.high - e.close.shift()).abs(), (e.low - e.close.shift()).abs()], axis=1).max(axis=1)
    w = lambda x: pd.Series(x, index=e.index).ewm(alpha=1 / 14, adjust=False).mean()
    atr_w = w(tr); pdi, mdi = 100 * w(pdm) / atr_w, 100 * w(mdm) / atr_w
    adx = w((100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)).fillna(0))
    up = (pdi > mdi) & (pdi.shift() <= mdi.shift()) & (adx >= adx_min)
    dn = (pdi < mdi) & (pdi.shift() >= mdi.shift()) & (adx >= adx_min)
    up, dn = _tf(up, dn, e, use_trend)
    return _finish(e, up, dn)


def f_nr7(e, raw, tf, use_trend):
    """NR7 (Toby Crabel): the narrowest bar of the last 7; trade the first close beyond its high/low within 6 bars."""
    rng = e.high - e.low
    nr = (rng == rng.rolling(7).min()).to_numpy()
    n = np.arange(len(e))
    idx = pd.Series(np.where(nr, n, np.nan)).ffill().to_numpy()
    hi = pd.Series(np.where(nr, e.high, np.nan)).ffill(); lo = pd.Series(np.where(nr, e.low, np.nan)).ffill()
    age = pd.Series(n - idx)
    hi, lo, age = hi.shift(), lo.shift(), age.shift()
    hi.index = lo.index = age.index = e.index
    up = (e.close > hi) & (e.close.shift() <= hi) & (age < 6)
    dn = (e.close < lo) & (e.close.shift() >= lo) & (age < 6)
    up, dn = _tf(up.fillna(False), dn.fillna(False), e, use_trend)
    return _finish(e, up, dn)


def f_psar(e, raw, tf, use_trend):
    """Parabolic SAR (Welles Wilder) flip, step 0.02 / max 0.2."""
    h, l = e.high.to_numpy(), e.low.to_numpy(); n = len(h)
    d = np.ones(n); sar = l[0]; ep = h[0]; af = 0.02
    for i in range(1, n):
        sar = sar + af * (ep - sar)
        if d[i - 1] == 1:
            sar = min(sar, l[i - 1], l[i - 2] if i > 1 else l[i - 1])
            if l[i] < sar:
                d[i], sar, ep, af = -1, ep, l[i], 0.02
            else:
                d[i] = 1
                if h[i] > ep: ep, af = h[i], min(af + 0.02, 0.2)
        else:
            sar = max(sar, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
            if h[i] > sar:
                d[i], sar, ep, af = 1, ep, h[i], 0.02
            else:
                d[i] = -1
                if l[i] < ep: ep, af = l[i], min(af + 0.02, 0.2)
    d = pd.Series(d, index=e.index)
    up, dn = _tf((d == 1) & (d.shift() == -1), (d == -1) & (d.shift() == 1), e, use_trend, strict=True)
    return _finish(e, up, dn)


def f_pivots(e, raw, tf, mode):
    """Classic floor pivots from yesterday's high/low/close. 'bounce': wick through S1/R1 and close back inside;
    'break': close through R1 (buy) / S1 (sell). First signal per side per day."""
    dd = e.groupby("date").agg(h=("high", "max"), l=("low", "min"), c=("close", "last")).shift()
    p = (dd.h + dd.l + dd.c) / 3
    dd["r1"], dd["s1"] = 2 * p - dd.l, 2 * p - dd.h
    m = e.join(dd[["r1", "s1"]], on="date")
    if mode == "bounce":
        up = (m.low < m.s1) & (m.close > m.s1) & (e.body > 0); dn = (m.high > m.r1) & (m.close < m.r1) & (e.body < 0)
    else:
        up = (m.close > m.r1) & (m.close.shift() <= m.r1); dn = (m.close < m.s1) & (m.close.shift() >= m.s1)
    up, dn = up.fillna(False), dn.fillna(False)
    up = up & (up.groupby(e.date).cumsum() == 1); dn = dn & (dn.groupby(e.date).cumsum() == 1)
    return _finish(e, up, dn)


def f_cci(e, raw, tf, use_trend):
    """CCI 20 (Donald Lambert): crosses back above -100 = buy, back below +100 = sell."""
    tp = (e.high + e.low + e.close) / 3; ma = tp.rolling(20).mean()
    md = (tp - ma).abs().rolling(20).mean()          # close approximation of mean deviation, much faster
    cci = (tp - ma) / (0.015 * md)
    up = (cci > -100) & (cci.shift() <= -100); dn = (cci < 100) & (cci.shift() >= 100)
    up, dn = _tf(up.fillna(False), dn.fillna(False), e, use_trend)
    return _finish(e, up, dn)


def make_engulf(swings):
    def f_engulf(e, raw, tf, use_trend):
        """Engulfing candle at a swing level: bullish engulfing whose low is within 0.5 ATR of the last confirmed
        swing low = buy; mirror at swing highs."""
        sh, sl = swings(e)
        sh, sl = pd.Series(sh, index=e.index), pd.Series(sl, index=e.index)
        po, pc = e.open.shift(), e.close.shift()
        bull = (pc < po) & (e.close > e.open) & (e.close >= po) & (e.open <= pc)
        bear = (pc > po) & (e.close < e.open) & (e.close <= po) & (e.open >= pc)
        up = bull & ((e.low - sl).abs() <= 0.5 * e.atr); dn = bear & ((e.high - sh).abs() <= 0.5 * e.atr)
        up, dn = _tf(up.fillna(False), dn.fillna(False), e, use_trend)
        return _finish(e, up, dn)
    return f_engulf


def f_pinbar(e, raw, tf, use_trend):
    """Pin bar / hammer: lower wick >= 2/3 of a bar at least 1 ATR tall = buy; shooting star = sell."""
    rng = (e.high - e.low).replace(0, np.nan)
    lw = np.minimum(e.open, e.close) - e.low; uw = e.high - np.maximum(e.open, e.close)
    big = rng >= e.atr.shift()
    up = big & (lw / rng >= 2 / 3); dn = big & (uw / rng >= 2 / 3)
    up, dn = _tf(up.fillna(False), dn.fillna(False), e, use_trend)
    return _finish(e, up, dn)


def f_ribbon(e, raw, tf):
    """EMA ribbon pullback: 8 > 21 > 55 stacked up, bar dips to the 21 EMA and closes back above the 8 = buy."""
    a, b, c = ema(e.close, 8), ema(e.close, 21), ema(e.close, 55)
    up = (a > b) & (b > c) & (e.low <= b) & (e.close > a); dn = (a < b) & (b < c) & (e.high >= b) & (e.close < a)
    return _finish(e, up, dn)


def f_connors3(e, raw, tf):
    """Connors-style: 3 lower closes in a row above the 200 EMA (trend not down) = buy the dip; mirror = sell."""
    dc = e.close < e.close.shift(); uc = e.close > e.close.shift()
    up = dc & dc.shift(fill_value=False) & dc.shift(2, fill_value=False) & (e.close > e.ema200) & (e.trend >= 0)
    dn = uc & uc.shift(fill_value=False) & uc.shift(2, fill_value=False) & (e.close < e.ema200) & (e.trend <= 0)
    return _finish(e, up, dn)


def make_silver_bullet(f_fvg):
    def f_silver_bullet(e, raw, tf, use_trend):
        """ICT 'Silver Bullet': first fair-value-gap retest signal during 15:00-16:00 UTC (10-11 New York)."""
        win = (e.tod >= 15 * 60) & (e.tod < 16 * 60)
        sig = f_fvg(e, raw, tf, 12, use_trend).signal.where(win, 0)
        first = sig.ne(0) & (sig.ne(0).groupby(e.date).cumsum() == 1)
        return _finish(e, first & (sig > 0), first & (sig < 0))
    return f_silver_bullet

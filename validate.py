"""Institutional-style validation of the gold bots: walk-forward optimisation + Monte Carlo confidence intervals.

For each bot a grid of (signal variant x regime filter x exit x session) is backtested ONCE over all data at
0.01 lot with real bar spreads, $0.03 slippage on entries and stop exits, and a Friday 20:45 UTC flatten (weekend
gap protection). Walk-forward: every step, pick the grid cell with the best (profit / max drawdown) on the
TRAIN window only (needs >= 10 trades and a profit, otherwise stay flat), then trade it on the next, unseen
TEST window. The stitched test windows are the honest out-of-sample (OOS) result. The live bot's frozen
settings are scored on the same OOS windows for comparison.
Monte Carlo: 5,000 bootstrap resamples of OOS trading days (Sharpe, Sortino, max drawdown, Calmar) and of
OOS trades (profit factor) -> 5th / 50th / 95th percentiles.

Writes validate_wfo.csv (per bot summary), validate_windows.csv (what was picked each window) and
validate_filters.csv (static effect of each regime filter / exit on the frozen setup).
"""
from __future__ import annotations

import copy, itertools, os, sys, time
sys.path.insert(0, os.getcwd())
import numpy as np
import pandas as pd
import gold_research as g
import gold_merge as gm
from backtest import load_csv, resample, run
from settings import load_config
from strategy import compute_signals, atr

SLIP_POINTS = 30          # $0.03 adverse fill on entries and stop exits
FRIDAY_FLAT = "20:45"
RNG = np.random.default_rng(11)
FILES = {"M1": "data/XAUUSDm_M1.csv", "M5": "data/XAUUSDm_M5_long.csv"}

# exits: name -> (sl_atr_mult, rr, breakeven_at_r, trail_atr_mult, chandelier_atr_mult)
EXITS = {"1.5x2": (1.5, 2.0, 0, 0, 0), "2x2": (2.0, 2.0, 0, 0, 0), "2x3": (2.0, 3.0, 0, 0, 0), "3x2": (3.0, 2.0, 0, 0, 0),
         "2x2+BE": (2.0, 2.0, 0.5, 0, 0), "trail": (1.5, 20.0, 1.0, 1.5, 0), "trail-wide": (2.0, 20.0, 1.0, 2.5, 0),
         "chandelier-3": (2.0, 20.0, 0, 0, 3.0), "chandelier-4": (3.0, 20.0, 0, 0, 4.0)}
SESS = {k: g.SESSIONS[k] for k in ("all", "london_ny", "ny", "asia")}


# ------------------------------------------------------------------ regime filters (no look-ahead)
def regime_columns(e: pd.DataFrame) -> pd.DataFrame:
    up_m, dn_m = e.high.diff(), -e.low.diff()
    pdm = np.where((up_m > dn_m) & (up_m > 0), up_m, 0.0); mdm = np.where((dn_m > up_m) & (dn_m > 0), dn_m, 0.0)
    tr = pd.concat([e.high - e.low, (e.high - e.close.shift()).abs(), (e.low - e.close.shift()).abs()], axis=1).max(axis=1)
    w = lambda x: pd.Series(x, index=e.index).ewm(alpha=1 / 14, adjust=False).mean()
    a = w(tr); pdi, mdi = 100 * w(pdm) / a, 100 * w(mdm) / a
    e["adx"] = w((100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)).fillna(0))
    lp = np.log(e.close)
    v1 = lp.diff().rolling(256).var(); v16 = (lp - lp.shift(16)).rolling(256).var()
    e["hurst"] = 0.5 * np.log(v16 / (16 * v1)) / np.log(16) + 0.5          # variance-ratio Hurst estimate
    gk = 0.5 * np.log(e.high / e.low) ** 2 - (2 * np.log(2) - 1) * np.log(e.close / e.open) ** 2
    e["gk"] = gk.rolling(30).mean()
    e["gk_pct"] = e.gk.rolling(2000, min_periods=500).rank(pct=True)          # vs the last 2000 bars
    return e


FILTERS = {
    "none": lambda e: pd.Series(True, index=e.index),
    "ADX>=20 (trending)": lambda e: e.adx >= 20,
    "ADX<20 (ranging)": lambda e: e.adx < 20,
    "Hurst>0.5 (trending)": lambda e: e.hurst > 0.5,
    "Hurst<0.5 (mean-reverting)": lambda e: e.hurst < 0.5,
    "GK vol not extreme (10-90%)": lambda e: (e.gk_pct > 0.10) & (e.gk_pct < 0.90),
}


# ------------------------------------------------------------------ bots
def pullback(e, raw, tf, lb, band):
    cfg = load_config("config_cent.toml")
    p = dict(cfg["strategy"], pullback_lookback=lb)
    if not band:
        p.update(min_atr=0, max_atr=1e9)
    s = compute_signals(raw, resample(raw, 3600), p, 60, 3600)
    out = e.copy(); out["signal"] = s["signal"].to_numpy(); return out


def pair9(e, raw, tf):
    a = g.f_inside_bar(e, raw, tf, False).signal.reset_index(drop=True)
    b = g.f_donchian(e, raw, tf, 20, False).signal.reset_index(drop=True)
    L = ((a == 1) & gm.recent(b, 1)) | ((b == 1) & gm.recent(a, 1))
    S = ((a == -1) & gm.recent(b, -1)) | ((b == -1) & gm.recent(a, -1))
    return g.finish(e, (L & ~S).to_numpy(), (S & ~L).to_numpy())


BOTS = {
    # name: (tf, {variant: signal fn}, frozen (variant, filter, exit, session), train weeks, test weeks)
    "#1 Gold trend pullback (M1)": ("M1", {"lb3 ATR 3-6": lambda e, r: pullback(e, r, "M1", 3, True),
                                           "lb6 ATR 3-6": lambda e, r: pullback(e, r, "M1", 6, True),
                                           "lb3 any ATR": lambda e, r: pullback(e, r, "M1", 3, False)},
                                    ("lb3 ATR 3-6", "none", "2x2", "all"), 6, 2),
    "#7 Gold fade big candle (M1)": ("M1", {f"k={k}": (lambda k: lambda e, r: g.f_fade(e, r, "M1", k))(k) for k in (1.5, 2.0, 3.0)},
                                     ("k=2.0", "none", "3x2", "ny"), 6, 2),
    "#8 Gold inside-bar break (M5)": ("M5", {"no trend filter": lambda e, r: g.f_inside_bar(e, r, "M5", False),
                                             "with H1 trend": lambda e, r: g.f_inside_bar(e, r, "M5", True)},
                                      ("no trend filter", "none", "trail-wide", "all"), 12, 4),
    "#9 cand. Inside-bar + Donchian (M5)": ("M5", {"pair": lambda e, r: pair9(e, r, "M5")},
                                            ("pair", "none", "3x2", "asia"), 12, 4),
}


def backtest(sig, tf, exit_name, session, friday=FRIDAY_FLAT, slip=SLIP_POINTS):
    slm, rr, be, trail, chand = EXITS[exit_name]
    cfg = copy.deepcopy(g.base)
    cfg["symbol"].update(entry_timeframe=tf, trend_timeframe="H1")
    cfg["strategy"].update(sl_atr_mult=slm, rr=rr)
    cfg["risk"].update(breakeven_at_r=be, trail_atr_mult=trail, chandelier_atr_mult=chand, max_hold_minutes=0,
                       slippage_points=slip, flatten_friday_at=friday)
    cfg["session"].update(SESS[session])
    tr, _ = run(cfg, sig, sig)
    if tr.empty:
        return pd.DataFrame(columns=["time", "exit_time", "pnl"])
    tr["time"] = pd.to_datetime(tr.time); tr["exit_time"] = pd.to_datetime(tr.exit_time)
    return tr[["time", "exit_time", "pnl", "reason"]]


def max_dd(pnl: np.ndarray) -> float:
    eq = np.cumsum(pnl); return float((eq - np.maximum.accumulate(np.concatenate([[0], eq]))[1:]).min()) if len(eq) else 0.0


def metrics(daily: np.ndarray, trades: np.ndarray) -> dict:
    sd = daily.std(ddof=1) if len(daily) > 1 else 0
    dsd = daily[daily < 0].std(ddof=1) if (daily < 0).sum() > 1 else 0
    dd = max_dd(daily)
    gl = -trades[trades < 0].sum()
    return dict(per_day=daily.mean(), sharpe=daily.mean() / sd * np.sqrt(252) if sd else 0.0,
                sortino=daily.mean() / dsd * np.sqrt(252) if dsd else 0.0, max_dd=dd,
                calmar=daily.mean() * 252 / -dd if dd < 0 else 0.0,
                pf=trades[trades > 0].sum() / gl if gl else 0.0)


def monte_carlo(daily: np.ndarray, trades: np.ndarray, n=5000) -> dict:
    out = {k: [] for k in ("per_day", "sharpe", "sortino", "max_dd", "calmar", "pf")}
    for _ in range(n):
        d = RNG.choice(daily, len(daily), replace=True); t = RNG.choice(trades, len(trades), replace=True) if len(trades) else trades
        for k, v in metrics(d, t).items():
            out[k].append(v)
    res = {}
    for k, v in out.items():
        lo, med, hi = np.percentile(v, [5, 50, 95]); res[k] = (round(lo, 2), round(med, 2), round(hi, 2))
    paths = RNG.choice(daily, size=(n, 60), replace=True).cumsum(axis=1)
    res["p_lose_100_in_60d_pct"] = round(float((paths.min(axis=1) <= -100).mean() * 100), 1)
    return res


def main():
    t_start = time.time()
    data = {tf: load_csv(f) for tf, f in FILES.items()}
    E = {tf: regime_columns(g.prep(df, tf)) for tf, df in data.items()}
    summary, windows, filt_rows = [], [], []
    for bot, (tf, variants, frozen, train_w, test_w) in BOTS.items():
        e, raw = E[tf], data[tf]
        cache = {}
        for vname, fn in variants.items():
            base_sig = fn(e, raw)
            for fname, ff in FILTERS.items():
                sig = base_sig.copy(); sig.loc[~ff(e).fillna(False).to_numpy(), "signal"] = 0
                for xname, sname in itertools.product(EXITS, SESS):
                    cache[(vname, fname, xname, sname)] = backtest(sig, tf, xname, sname)
        print(f"{bot}: {len(cache)} grid cells in {time.time() - t_start:.0f}s", flush=True)

        # static effect of filters / exits / weekend flatten on the frozen setup (full period)
        days_all = pd.bdate_range(e.time.iloc[0].normalize(), e.time.iloc[-1].normalize())
        def full(tr):
            d = tr.groupby(tr.exit_time.dt.normalize()).pnl.sum().reindex(days_all, fill_value=0.0).to_numpy()
            return dict(per_day=round(d.mean(), 2), worst_day=round(d.min(), 1), max_dd=round(max_dd(d), 1), trades=len(tr))
        v0, f0, x0, s0 = frozen
        for fname in FILTERS:
            filt_rows.append(dict(bot=bot, change=f"filter: {fname}", **full(cache[(v0, fname, x0, s0)])))
        for xname in EXITS:
            filt_rows.append(dict(bot=bot, change=f"exit: {xname}", **full(cache[(v0, f0, xname, s0)])))
        sig0 = variants[v0](e, raw)
        filt_rows.append(dict(bot=bot, change="no Friday flatten (hold over weekend)", **full(backtest(sig0, tf, x0, s0, friday=""))))
        filt_rows.append(dict(bot=bot, change="no slippage", **full(backtest(sig0, tf, x0, s0, slip=0))))

        # walk-forward
        start = e.time.iloc[0].normalize() + pd.Timedelta(days=1)
        end = e.time.iloc[-1].normalize()
        oos_wfo, oos_frozen, oos_days = [], [], []
        t0 = start
        while t0 + pd.Timedelta(weeks=train_w + test_w) <= end + pd.Timedelta(days=3):
            tr_a, tr_b = t0, t0 + pd.Timedelta(weeks=train_w)
            te_a, te_b = tr_b, min(tr_b + pd.Timedelta(weeks=test_w), end + pd.Timedelta(days=1))
            best, best_score = None, -np.inf
            for key, tr in cache.items():
                x = tr[(tr.time >= tr_a) & (tr.time < tr_b)]
                if len(x) < 10 or x.pnl.sum() <= 0:
                    continue
                sc = x.pnl.sum() / max(10.0, -max_dd(x.pnl.to_numpy()))
                if sc > best_score:
                    best, best_score = key, sc
            te_days = pd.bdate_range(te_a, te_b - pd.Timedelta(days=1))
            pick = cache[best][(cache[best].time >= te_a) & (cache[best].time < te_b)] if best else cache[frozen].iloc[0:0]
            fz = cache[frozen][(cache[frozen].time >= te_a) & (cache[frozen].time < te_b)]
            oos_wfo.append(pick); oos_frozen.append(fz); oos_days.append(te_days)
            windows.append(dict(bot=bot, train=f"{tr_a.date()}..{(tr_b - pd.Timedelta(days=1)).date()}",
                                test=f"{te_a.date()}..{(te_b - pd.Timedelta(days=1)).date()}",
                                picked=" | ".join(best) if best else "stay flat",
                                test_pnl_wfo=round(pick.pnl.sum(), 2), test_pnl_frozen=round(fz.pnl.sum(), 2)))
            t0 += pd.Timedelta(weeks=test_w)
        days = pd.DatetimeIndex(np.concatenate([d.values for d in oos_days]))
        for label, parts in (("walk-forward", oos_wfo), ("frozen live settings", oos_frozen)):
            tr = pd.concat(parts) if parts else pd.DataFrame(columns=["exit_time", "pnl"])
            daily = tr.groupby(tr.exit_time.dt.normalize()).pnl.sum().reindex(days, fill_value=0.0).to_numpy() if len(tr) else np.zeros(len(days))
            m = metrics(daily, tr.pnl.to_numpy())
            mc = monte_carlo(daily, tr.pnl.to_numpy())
            summary.append(dict(bot=bot, method=label, oos_days=len(days), oos_from=str(days.min().date()), oos_to=str(days.max().date()),
                                trades=len(tr), per_day=round(m["per_day"], 2), worst_day=round(daily.min(), 1),
                                sharpe=round(m["sharpe"], 2), sortino=round(m["sortino"], 2), max_dd=round(m["max_dd"], 1),
                                calmar=round(m["calmar"], 2), pf=round(m["pf"], 2),
                                mc_per_day_5_50_95=mc["per_day"], mc_sharpe_5_50_95=mc["sharpe"], mc_max_dd_5_50_95=mc["max_dd"],
                                mc_pf_5_50_95=mc["pf"], mc_calmar_5_50_95=mc["calmar"],
                                p_lose_100_in_60d_pct=mc["p_lose_100_in_60d_pct"]))
            print(summary[-1], flush=True)
        pd.DataFrame(summary).to_csv("validate_wfo.csv", index=False)
        pd.DataFrame(windows).to_csv("validate_windows.csv", index=False)
        pd.DataFrame(filt_rows).to_csv("validate_filters.csv", index=False)
    print(f"done in {time.time() - t_start:.0f}s")


if __name__ == "__main__":
    main()

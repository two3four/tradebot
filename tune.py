"""Grid-search the strategy on an in-sample period, then check the best settings out-of-sample.

    python tune.py --csv data/XAUUSDm_M5.csv --tf M5 --split 2026-07-01

Results go to tune_results.csv. Only trust settings that ALSO hold up out-of-sample, and prefer
settings whose neighbours score similarly (a lone spike is usually luck).
"""
from __future__ import annotations

import argparse
import copy
import itertools
import time

import pandas as pd

from backtest import load_csv, run, signals_for
from settings import load_config

# Parameters that change the signals (signals are cached per combination of these)
SIGNAL_GRID = {
    "trend_timeframe": ["M15", "H1"],
    "pullback_lookback": [3, 6],
    "max_atr": [6.0, 50.0],
}
# Parameters that only change trade management / filtering
TRADE_GRID = {
    "sl_atr_mult": [1.0, 1.5, 2.0, 2.5],
    "rr": [1.0, 1.5, 2.0, 3.0],
    "breakeven_at_r": [0.0, 1.0],
    "session": [("09:00", "21:00"), ("12:00", "18:00")],
}


FAST_SIGNAL_GRID = {
    "trend_timeframe": ["M15", "H1"],
    "pullback_lookback": [3],
    "min_atr": [0.4, 2.0, 3.0],          # only trade when candles are big vs. the spread
}
FAST_TRADE_GRID = {
    "sl_atr_mult": [1.0, 1.5, 2.0, 3.0],
    "rr": [0.75, 1.0, 1.5, 2.0],
    "breakeven_at_r": [0.0, 0.5],
    "max_hold_minutes": [10, 20, 45],
    "session": [("12:00", "18:00")],
}


# BTC (24/7). ATR values are in USD and come from BTCUSDc history: M1 median ~$47, M5 median ~$110.
BTC_SIGNAL_GRID = {
    "trend_timeframe": ["M15", "H1"],
    "pullback_lookback": [3],
    "atr_band": ["low", "mid", "high"],   # resolved per timeframe in apply()
}
BTC_TRADE_GRID = {
    "sl_atr_mult": [1.0, 1.5, 2.0, 3.0],
    "rr": [1.0, 1.5, 2.0],
    "breakeven_at_r": [0.0, 0.5],
    "max_hold_minutes": [10, 30, 0],
    "session": [("00:00", "23:59"), ("12:00", "18:00"), ("13:00", "21:00")],
}
ATR_BANDS = {  # (min_atr, max_atr) per entry timeframe: all / skip quiet / only volatile
    "M1": {"low": (0, 1e9), "mid": (35, 160), "high": (70, 1e9)},
    "M5": {"low": (0, 1e9), "mid": (80, 310), "high": (160, 1e9)},
}


def stats(trades: pd.DataFrame, eq: pd.Series, start: float) -> dict:
    if trades.empty:
        return {"trades": 0, "pf": 0.0, "net_pct": 0.0, "win": 0.0, "dd_pct": 0.0, "avg_r": 0.0}
    gw, gl = trades.pnl[trades.pnl > 0].sum(), -trades.pnl[trades.pnl <= 0].sum()
    return {"trades": len(trades), "pf": round(gw / gl, 3) if gl else 99.0,
            "net_pct": round(trades.pnl.sum() / start * 100, 2),
            "win": round((trades.pnl > 0).mean() * 100, 1),
            "dd_pct": round((eq / eq.cummax() - 1).min() * 100, 2),
            "avg_r": round(trades.r_mult.mean(), 3)}


def apply(cfg: dict, combo: dict) -> dict:
    c = copy.deepcopy(cfg)
    for k, v in combo.items():
        if k == "trend_timeframe":
            c["symbol"]["trend_timeframe"] = v
        elif k == "atr_band":
            c["strategy"]["min_atr"], c["strategy"]["max_atr"] = ATR_BANDS[c["symbol"]["entry_timeframe"]][v]
        elif k == "session":
            c["session"]["trade_start"], c["session"]["trade_end"] = v
        elif k in ("breakeven_at_r", "max_hold_minutes"):
            c["risk"][k] = v
        else:
            c["strategy"][k] = v
    return c


def grid(g: dict):
    keys = list(g)
    for vals in itertools.product(*g.values()):
        yield dict(zip(keys, vals))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--csv", required=True)
    ap.add_argument("--tf", default="M5", help="entry timeframe of the CSV")
    ap.add_argument("--split", required=True, help="first date of the out-of-sample period")
    ap.add_argument("--min-trades", type=int, default=100)
    ap.add_argument("--top", type=int, default=10)
    ap.add_argument("--preset", choices=["default", "fast", "btc"], default="default")
    ap.add_argument("--out", default="tune_results.csv")
    args = ap.parse_args()
    sg, tg = {"fast": (FAST_SIGNAL_GRID, FAST_TRADE_GRID), "btc": (BTC_SIGNAL_GRID, BTC_TRADE_GRID)}.get(args.preset, (SIGNAL_GRID, TRADE_GRID))

    base = load_config(args.config)
    base["symbol"]["entry_timeframe"] = args.tf
    data = load_csv(args.csv)
    split = pd.Timestamp(args.split)
    start_bal = base["backtest"]["initial_balance"]
    n_runs = len(list(grid(sg))) * len(list(grid(tg)))
    print(f"{len(data):,} bars, in-sample < {split.date()} <= out-of-sample, {n_runs} combinations")

    rows, t0 = [], time.time()
    for sc in grid(sg):
        cfg_s = apply(base, sc)
        sig = signals_for(cfg_s, data)                      # indicators on full history (no look-ahead)
        is_mask = sig["time"] < split
        sig_is, sig_oos = sig[is_mask].reset_index(drop=True), sig[~is_mask].reset_index(drop=True)
        for tc in grid(tg):
            combo = {**sc, **tc}
            cfg = apply(cfg_s, tc)
            tr, eq = run(cfg, None, sig_is)
            row = {**combo, **{f"is_{k}": v for k, v in stats(tr, eq, start_bal).items()}}
            tr, eq = run(cfg, None, sig_oos)
            row.update({f"oos_{k}": v for k, v in stats(tr, eq, start_bal).items()})
            rows.append(row)
        print(f"  {len(rows)}/{n_runs} done ({time.time() - t0:.0f}s)")

    res = pd.DataFrame(rows)
    res["session"] = res["session"].map(lambda s: f"{s[0]}-{s[1]}")
    res.to_csv(args.out, index=False)

    ok = res[res.is_trades >= args.min_trades].sort_values("is_pf", ascending=False)
    cols = list(sg) + list(tg) + ["is_trades", "is_pf", "is_net_pct", "is_dd_pct",
                                                   "oos_trades", "oos_pf", "oos_net_pct", "oos_dd_pct"]
    pd.set_option("display.width", 250)
    print(f"\nTop {args.top} by in-sample profit factor (min {args.min_trades} trades):")
    print(ok[cols].head(args.top).to_string(index=False))
    print(f"\nIn-sample profitable combos: {(ok.is_pf > 1).sum()}/{len(ok)}")
    print(f"Out-of-sample profitable among the top {args.top}: {(ok.head(args.top).oos_pf > 1).sum()}")
    print(f"Out-of-sample profitable overall: {(res[res.oos_trades >= 30].oos_pf > 1).sum()}/{(res.oos_trades >= 30).sum()}")


if __name__ == "__main__":
    main()

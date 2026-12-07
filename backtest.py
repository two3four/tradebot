"""Bar-by-bar backtest of the same strategy and risk rules the live bot uses.

    python backtest.py --days 60                 # download history from your MT5 terminal
    python backtest.py --csv xauusd_m1.csv       # or use a CSV: time,open,high,low,close[,spread]

Assumptions (deliberately conservative):
  * signal on bar close -> fill at next bar open; buys pay the spread
  * if SL and TP are both inside one bar, the SL is assumed to hit first
  * commission charged per lot round-turn; no slippage beyond spread
"""
from __future__ import annotations

import argparse
import math

import numpy as np
import pandas as pd

from settings import TF_SECONDS, in_session, load_config
from strategy import compute_signals


def load_csv(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    df["time"] = pd.to_datetime(df["time"])
    return df.sort_values("time").reset_index(drop=True)


def resample(df: pd.DataFrame, tf_sec: int) -> pd.DataFrame:
    out = (df.set_index("time")
             .resample(f"{tf_sec}s", label="left", closed="left")
             .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
             .dropna().reset_index())
    return out


def signals_for(cfg: dict, data: pd.DataFrame) -> pd.DataFrame:
    s = cfg["symbol"]
    etf_sec, ttf_sec = TF_SECONDS[s["entry_timeframe"]], TF_SECONDS[s["trend_timeframe"]]
    return compute_signals(data, resample(data, ttf_sec), cfg["strategy"], etf_sec, ttf_sec)


def run(cfg: dict, data: pd.DataFrame, sig: pd.DataFrame | None = None) -> tuple[pd.DataFrame, pd.Series]:
    """Simulate. Pass a precomputed `sig` (from signals_for) to skip indicator work when tuning."""
    p, r, sess, bt = cfg["strategy"], cfg["risk"], cfg["session"], cfg["backtest"]
    if sig is None:
        sig = signals_for(cfg, data)
    etf_sec = TF_SECONDS[cfg["symbol"]["entry_timeframe"]]
    max_hold = r.get("max_hold_minutes", 0) * 60          # time stop, 0 = off

    pt, cs = bt["point"], bt["contract_size"]
    spread = (sig["spread"].to_numpy(float) if "spread" in sig else
              np.full(len(sig), bt["default_spread_points"], float)) * pt
    t = sig["time"].dt.to_pydatetime()
    o, h, l, c = (sig[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    atr_v, signal = sig["atr"].to_numpy(float), sig["signal"].to_numpy(int)
    lvl_sl = sig["sl_price"].to_numpy(float) if "sl_price" in sig else None    # chart-level stops (bot #11)
    lvl_tp = sig["tp_price"].to_numpy(float) if "tp_price" in sig else None

    balance = bt["initial_balance"]
    equity_curve, trades = [], []
    pos = None
    day, day_start_bal, day_entries, halted = None, balance, 0, False
    day_losses, max_losses = 0, r.get("max_losses_per_day", 0)   # stop for the day after N losing trades
    last_entry_i = -10**9
    be_off = r["breakeven_offset_points"] * pt
    slip = r.get("slippage_points", 0) * pt              # adverse fill on entries and stop exits
    chand = r.get("chandelier_atr_mult", 0)              # trail from the best price since entry, from bar 1
    fri_flat = r.get("flatten_friday_at", "")            # "HH:MM": close everything Friday at/after this time
    fri_min = int(fri_flat[:2]) * 60 + int(fri_flat[3:]) if fri_flat else None

    for i in range(len(sig) - 1):
        if t[i].date() != day:
            day, day_start_bal, day_entries, halted = t[i].date(), balance, 0, False
            day_losses = 0

        # ---- manage open position on bar i ----
        if pos is not None:
            d = pos["dir"]
            # bid-side extremes for a long exit, ask-side for a short exit
            hi = h[i] if d == 1 else h[i] + spread[i]
            lo = l[i] if d == 1 else l[i] + spread[i]
            exit_px, why = None, None
            if (d == 1 and lo <= pos["sl"]) or (d == -1 and hi >= pos["sl"]):
                exit_px, why = pos["sl"] - d * slip, "SL" if (pos["sl"] - pos["entry"]) * d < 0 else "BE/trail"
            elif (d == 1 and hi >= pos["tp"]) or (d == -1 and lo <= pos["tp"]):
                exit_px, why = pos["tp"], "TP"
            elif sess["close_all_at_end"] and not in_session(t[i], sess):
                exit_px, why = (c[i] if d == 1 else c[i] + spread[i]), "session"
            elif max_hold and (t[i] - pos["time"]).total_seconds() + etf_sec >= max_hold:
                exit_px, why = (c[i] if d == 1 else c[i] + spread[i]), "time"
            elif fri_min is not None and t[i].weekday() == 4 and t[i].hour * 60 + t[i].minute >= fri_min:
                exit_px, why = (c[i] if d == 1 else c[i] + spread[i]), "friday"
            if exit_px is not None:
                pnl = (exit_px - pos["entry"]) * d * pos["lots"] * cs - bt["commission_per_lot"] * pos["lots"]
                balance += pnl
                if pnl < 0:
                    day_losses += 1
                    if max_losses and day_losses >= max_losses:
                        halted = True
                trades.append({**{k: pos[k] for k in ("time", "dir", "entry", "lots", "R")},
                               "exit_time": t[i], "exit": exit_px, "reason": why, "pnl": pnl,
                               "r_mult": (exit_px - pos["entry"]) * d / pos["R"]})
                pos = None
            else:
                # move stops using this bar's extremes (effective from next bar)
                fav = (hi - pos["entry"]) if d == 1 else (pos["entry"] - lo)
                be_px = pos["entry"] + d * be_off
                at_be = (pos["sl"] - be_px) * d >= 0
                if r["breakeven_at_r"] > 0 and not at_be and fav >= r["breakeven_at_r"] * pos["R"]:
                    pos["sl"], at_be = be_px, True
                if chand > 0:
                    pos["best"] = max(pos.get("best", pos["entry"] * d), (hi if d == 1 else -lo) * 1.0)
                    cand = (pos["best"] - chand * atr_v[i]) if d == 1 else (-pos["best"] + chand * atr_v[i])
                    if (cand - pos["sl"]) * d > 0:
                        pos["sl"] = cand
                if r["trail_atr_mult"] > 0 and at_be:
                    ref = c[i] if d == 1 else c[i] + spread[i]
                    cand = ref - d * atr_v[i] * r["trail_atr_mult"]
                    if (cand - pos["sl"]) * d > 0:
                        pos["sl"] = cand

        equity_curve.append(balance)

        # ---- daily loss limit (closed P/L; floating checked conservatively via SL risk) ----
        if balance - day_start_bal <= -day_start_bal * r["max_daily_loss_pct"] / 100:
            halted = True

        # ---- new entry at next bar open ----
        if r.get("stop_if_equity_below", 0) and balance < r["stop_if_equity_below"]:
            halted = True
        if r.get("daily_profit_target", 0) and balance - day_start_bal >= r["daily_profit_target"]:
            halted = True                                   # target hit: done for the day
        if pos is None and signal[i] != 0 and not halted:
            nxt = i + 1
            if not in_session(t[nxt], sess):
                continue
            if fri_min is not None and t[nxt].weekday() == 4 and t[nxt].hour * 60 + t[nxt].minute >= fri_min - 60:
                continue                                    # no new trades in the last hour before the flatten
            if day_entries >= r["max_trades_per_day"] or i - last_entry_i < r["cooldown_bars"]:
                continue
            if spread[nxt] > r["max_spread_points"] * pt:
                continue
            d = int(signal[i])
            entry = o[nxt] + (spread[nxt] if d == 1 else 0.0) + d * slip
            R = atr_v[i] * p["sl_atr_mult"]
            if lvl_sl is not None:
                R = (entry - lvl_sl[i]) * d
                if R <= 0 or (lvl_tp[i] - entry) * d <= 0:
                    continue
            lots = math.floor(balance * r["risk_per_trade_pct"] / 100 / (R * cs) / 0.01) * 0.01
            if bt.get("fixed_lots"):          # mimics a demo account that always trades the min lot
                lots = bt["fixed_lots"]
            elif lots < 0.01:
                continue
            lots = round(lots, 2)
            if r.get("stop_at_loss", 0) > 0:          # fixed money stop instead of ATR-based
                R = r["stop_at_loss"] / (lots * cs)
            tp_dist = R * p["rr"] if lvl_tp is None else (lvl_tp[i] - entry) * d
            if r.get("close_at_profit", 0) > 0:      # quick take-profit in money (spread already in entry)
                tp_dist = (r["close_at_profit"] + bt["commission_per_lot"] * lots) / (lots * cs)
            pos = {"time": t[nxt], "dir": d, "entry": entry, "lots": lots, "R": R,
                   "sl": entry - d * R, "tp": entry + d * tp_dist}
            day_entries += 1
            last_entry_i = nxt

    eq = pd.Series(equity_curve, index=sig["time"].iloc[: len(equity_curve)])
    return pd.DataFrame(trades), eq


def report(trades: pd.DataFrame, eq: pd.Series, start_bal: float) -> None:
    if trades.empty:
        print("No trades. Loosen filters or test a longer period.")
        return
    wins, losses = trades[trades.pnl > 0], trades[trades.pnl <= 0]
    gross_win, gross_loss = wins.pnl.sum(), -losses.pnl.sum()
    dd = (eq / eq.cummax() - 1).min() * 100
    days = max((eq.index[-1] - eq.index[0]).days, 1)
    print(f"Period          {eq.index[0]:%Y-%m-%d} -> {eq.index[-1]:%Y-%m-%d} ({days} days)")
    print(f"Trades          {len(trades)}  ({len(trades) / days:.1f}/day)")
    print(f"Win rate        {len(wins) / len(trades) * 100:.1f}%")
    print(f"Net profit      {trades.pnl.sum():,.2f}  ({trades.pnl.sum() / start_bal * 100:+.1f}%)")
    print(f"Profit factor   {gross_win / gross_loss if gross_loss else float('inf'):.2f}")
    print(f"Avg R / trade   {trades.r_mult.mean():+.2f}")
    print(f"Max drawdown    {dd:.1f}%")
    print("Exit reasons    " + ", ".join(f"{k}: {v}" for k, v in trades.reason.value_counts().items()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--csv", help="CSV of entry-timeframe bars instead of MT5 history")
    ap.add_argument("--days", type=int, default=60, help="days of MT5 history to download")
    ap.add_argument("--out", default="trades.csv")
    args = ap.parse_args()
    cfg = load_config(args.config)

    if args.csv:
        data = load_csv(args.csv)
    else:
        import MetaTrader5 as mt5
        import mt5_client as mc
        mc.connect(cfg)
        data = mc.rates_range(cfg["symbol"]["name"], cfg["symbol"]["entry_timeframe"], args.days)
        mt5.shutdown()
        data = data[["time", "open", "high", "low", "close", "spread"]]

    print(f"Loaded {len(data):,} bars\n")
    trades, eq = run(cfg, data)
    report(trades, eq, cfg["backtest"]["initial_balance"])
    if not trades.empty:
        trades.to_csv(args.out, index=False)
        print(f"\nTrades saved to {args.out}")


if __name__ == "__main__":
    main()

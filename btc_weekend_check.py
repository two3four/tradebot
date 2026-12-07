"""Bot #6 (BTC 1-min range bounce, H1 sideways filter, BE +$0.50) on 10 weeks of MT5 1-minute bars:
weekday vs weekend, and with/without the guards. Bar backtest at 0.01 lot with the real bar spread.
The Binance heavy-flow filter is NOT included (no Binance data for this period)."""
import copy, os, sys
sys.path.insert(0, os.getcwd())
import numpy as np, pandas as pd
from settings import load_config
from backtest import load_csv, resample, run
from strategy import compute_signals

raw = load_csv("data/BTCUSDc_M1.csv")
cfg = load_config("config_btc_seconds.toml")
cfg["symbol"]["entry_timeframe"] = "M1"
cfg["backtest"].update(initial_balance=1e6, contract_size=1.0, point=0.01, commission_per_lot=0.0, fixed_lots=0.01)
cfg["risk"].update(stop_if_equity_below=0, max_daily_loss_pct=1e9, max_trades_per_day=10**6, max_hold_minutes=0,
                   cooldown_bars=0, max_open_positions=1)
print("median spread $", raw.spread.median() * 0.01)
rows = []
for label, sideways, ttf in (("G: H1 sideways only (live now)", True, 3600), ("old: no trend filter", False, 300)):
    p = dict(cfg["strategy"], only_when_sideways=sideways)
    sig = compute_signals(raw, resample(raw, ttf), p, 60, ttf)
    tr, _ = run(cfg, raw, sig)
    tr["t"] = pd.to_datetime(tr.time); tr["wkend"] = tr.t.dt.weekday >= 5
    days = pd.date_range(raw.time.min().normalize(), raw.time.max().normalize())
    d = tr.groupby(tr.t.dt.normalize()).pnl.sum().reindex(days, fill_value=0.0)
    wk = d[d.index.weekday < 5]; we = d[d.index.weekday >= 5]
    for name, x, part in (("weekdays", wk, tr[~tr.wkend]), ("weekends", we, tr[tr.wkend])):
        rows.append(dict(setup=label, days=name, n_days=len(x), trades=len(part), per_day=round(x.mean(), 2),
                         worst_day=round(x.min(), 2), up_days_pct=round((x > 0).mean() * 100),
                         win_pct=round((part.pnl > 0).mean() * 100) if len(part) else 0))
out = pd.DataFrame(rows); print(out.to_string(index=False)); out.to_csv("btc_weekend_check.csv", index=False)

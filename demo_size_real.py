"""Demo-size trades (= 0.01 standard lot = 1.00 cent lot, $1 per $1 gold move) on a $200 real account, with the
live guards: 3-loss daily stop, per-bot 25% daily loss limit, $100 equity floor (bot stops), Friday flatten,
$0.03 slippage. Also 0.5% risk for comparison. Monte Carlo: 5,000 bootstrapped 60-trading-day paths."""
import copy, os, sys
sys.path.insert(0, os.getcwd())
import numpy as np, pandas as pd
from settings import load_config
from backtest import load_csv, resample, run
from strategy import compute_signals
RNG = np.random.default_rng(3)
BOTS = {"#7": ("config_gold_fade.toml", "data/XAUUSDm_M1.csv", 60), "#8": ("config_gold_insidebar.toml", "data/XAUUSDm_M5_long.csv", 300)}
rows = []; daily = {}
for size in ("demo size (1.00 cent lot)", "0.5% risk"):
    for name, (cf, f, sec) in BOTS.items():
        cfg = load_config(cf); raw = load_csv(f)
        sig = compute_signals(raw, resample(raw, 3600), cfg["strategy"], sec, 3600)
        c = copy.deepcopy(cfg)
        c["backtest"].update(initial_balance=200.0, contract_size=1.0, point=0.001, commission_per_lot=0.0,
                             fixed_lots=1.0 if size.startswith("demo") else 0)
        c["risk"].update(stop_if_equity_below=100.0, slippage_points=30, flatten_friday_at="20:45")
        tr, eq = run(c, raw, sig)
        days = pd.bdate_range(raw.time.min().normalize(), raw.time.max().normalize())
        d = tr.groupby(pd.to_datetime(tr.exit_time).dt.normalize()).pnl.sum().reindex(days, fill_value=0.0)
        daily[(size, name)] = d
        bal = 200 + d.cumsum()
        hit_floor = bool((bal <= 100).any())
        # MC: does the $200 account fall to the $100 floor within 60 trading days?
        paths = 200 + RNG.choice(d.to_numpy(), size=(5000, 60), replace=True).cumsum(axis=1)
        rows.append(dict(size=size, bot=name, months=round(len(days) / 21, 1), per_day=round(d.mean(), 2),
                         worst_day=round(d.min(), 1), max_dd=round(float((bal - bal.cummax()).min()), 1),
                         hit_100_floor_in_backtest=hit_floor, mc_p_hit_100_in_60d=round(float((paths.min(axis=1) <= 100).mean() * 100), 1),
                         mc_p_below_150_in_60d=round(float((paths.min(axis=1) <= 150).mean() * 100), 1),
                         mc_median_after_60d=round(float(np.median(paths[:, -1])), 0)))
for size in ("demo size (1.00 cent lot)", "0.5% risk"):
    a, b = daily[(size, "#7")], daily[(size, "#8")]
    d = (a.reindex(a.index.union(b.index), fill_value=0) + b.reindex(a.index.union(b.index), fill_value=0)).loc[a.index.min():]
    paths = 200 + RNG.choice(d.to_numpy(), size=(5000, 60), replace=True).cumsum(axis=1)
    bal = 200 + d.cumsum()
    rows.append(dict(size=size, bot="#7 + #8 together (last 3.5 months)", months=round(len(d) / 21, 1), per_day=round(d.mean(), 2),
                     worst_day=round(d.min(), 1), max_dd=round(float((bal - bal.cummax()).min()), 1),
                     hit_100_floor_in_backtest=bool((bal <= 100).any()),
                     mc_p_hit_100_in_60d=round(float((paths.min(axis=1) <= 100).mean() * 100), 1),
                     mc_p_below_150_in_60d=round(float((paths.min(axis=1) <= 150).mean() * 100), 1),
                     mc_median_after_60d=round(float(np.median(paths[:, -1])), 0)))
out = pd.DataFrame(rows); print(out.to_string(index=False)); out.to_csv("demo_size_real.csv", index=False)

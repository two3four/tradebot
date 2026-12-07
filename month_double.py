import copy, os, sys; sys.path.insert(0, os.getcwd())
import numpy as np, pandas as pd
from settings import load_config
from backtest import load_csv, resample, run
from strategy import compute_signals
cfg = load_config("config_gold_fade.toml"); raw = load_csv("data/XAUUSDm_M1.csv")
sig = compute_signals(raw, resample(raw, 3600), cfg["strategy"], 60, 3600)
c = copy.deepcopy(cfg); c["backtest"].update(initial_balance=200.0, contract_size=1.0, point=0.001, commission_per_lot=0.0, fixed_lots=1.0)
c["risk"].update(stop_if_equity_below=100.0, slippage_points=30, flatten_friday_at="20:45")
tr, _ = run(c, raw, sig)
days = pd.bdate_range(raw.time.min().normalize(), raw.time.max().normalize())
d = tr.groupby(pd.to_datetime(tr.exit_time).dt.normalize()).pnl.sum().reindex(days, fill_value=0.0).to_numpy()
rng = np.random.default_rng(5)
for name, dd in (("best case (today's settings)", d), ("realistic (40% of profit)", d - d.mean() * 0.6)):
    m = rng.choice(dd, size=(20000, 21)).sum(axis=1)
    print(name, "| median month %+.0f | double (+200) %.1f%% | +100 or more %.1f%% | losing month %.1f%%" % (np.median(m), (m >= 200).mean()*100, (m >= 100).mean()*100, (m < 0).mean()*100))
mo = pd.Series(d, index=days).resample("ME").sum(); print("actual calendar months:", mo.round(0).to_dict())

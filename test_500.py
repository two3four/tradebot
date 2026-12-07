"""$500 account: #7 and #8 at several fixed sizes (1.00 cent lot = $1 per $1 gold move), all live guards,
$0.03 slippage, 3-loss stop, Friday flatten, $100 floor. Monthly results + Monte Carlo of 21-day months
(best case = today's settings; realistic = profit cut to 40%, as in #7's honest walk-forward test)."""
import copy, os, sys; sys.path.insert(0, os.getcwd())
import numpy as np, pandas as pd
from settings import load_config
from backtest import load_csv, resample, run
from strategy import compute_signals
BAL = 500.0; rng = np.random.default_rng(7)
BOTS = {"#7": ("config_gold_fade.toml", "data/XAUUSDm_M1.csv", 60), "#8": ("config_gold_insidebar.toml", "data/XAUUSDm_M5_long.csv", 300)}
rows = []; months = {}
for name, (cf, f, sec) in BOTS.items():
    cfg = load_config(cf); raw = load_csv(f)
    sig = compute_signals(raw, resample(raw, 3600), cfg["strategy"], sec, 3600)
    days = pd.bdate_range(raw.time.min().normalize(), raw.time.max().normalize())
    for size in (1, 2, 3, 4, 5, 6):
        c = copy.deepcopy(cfg)
        c["backtest"].update(initial_balance=BAL, contract_size=1.0, point=0.001, commission_per_lot=0.0, fixed_lots=float(size))
        c["risk"].update(stop_if_equity_below=100.0, slippage_points=30, flatten_friday_at="20:45")
        tr, _ = run(c, raw, sig)
        d = tr.groupby(pd.to_datetime(tr.exit_time).dt.normalize()).pnl.sum().reindex(days, fill_value=0.0)
        bal = BAL + d.cumsum()
        mo = d.resample("ME").sum(); full = mo.iloc[1:-1]          # drop partial first/last months
        months[(name, size)] = full.round(0).astype(int).tolist()
        r = dict(bot=name, size=f"{size}.00 cent lot", data_months=round(len(days) / 21, 1), trades=len(tr),
                 avg_full_month=round(full.mean()), worst_full_month=round(full.min()), worst_day=round(d.min()),
                 max_dd=round(float((bal - bal.cummax()).min())), stopped_by_floor=bool((bal <= 100).any()))
        for tag, dd in (("best", d.to_numpy()), ("real", d.to_numpy() - d.mean() * 0.6)):
            paths = BAL + rng.choice(dd, size=(10000, 63)).cumsum(axis=1)   # 3 months
            m1 = paths[:, 20] - BAL
            r[f"{tag}_median_month"] = round(float(np.median(m1)))
            r[f"{tag}_p_month_250+"] = round(float((m1 >= 250).mean() * 100))
            r[f"{tag}_p_losing_month"] = round(float((m1 < 0).mean() * 100))
            r[f"{tag}_p_lose_half_in_3mo"] = round(float((paths.min(axis=1) <= BAL / 2).mean() * 100), 1)
        rows.append(r)
out = pd.DataFrame(rows); pd.set_option("display.width", 250); print(out.to_string(index=False)); out.to_csv("test_500.csv", index=False)
for k, v in months.items(): print(k, "full months:", v)

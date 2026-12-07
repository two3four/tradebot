"""Step 2 of the gold research: turn the robust setups into account-size numbers.

Candidates: profitable in TUNE and TEST and in all three thirds of the data, with enough trades.
For each: daily P/L at 0.01 lot -> lot size needed for ~$9/day, worst day / max drawdown at that size,
the 'safe' lot (max drawdown <= 25% of the account), and a Monte Carlo (bootstrapped trading days,
60-day runs) of the chance the account drops below half. Also a combined portfolio of the best few
different strategies. Writes gold_sizing.csv.
"""
from __future__ import annotations

import os
import numpy as np
import pandas as pd

R = pd.read_csv("gold_research_results.csv")
ROB = R[(R.tune_per_day > 0) & (R.test_per_day > 0) & (R.thirds_positive == 3) & R.trades_file.notna()
        & (R.test_trades_day >= 0.3) & (R.all_pf >= 1.1)].copy()
ROB["score"] = ROB[["tune_per_day", "test_per_day"]].min(axis=1)       # judge by the weaker half
ROB = ROB.sort_values("score", ascending=False)
# keep the best variant of each (family, timeframe, params) so the list isn't 20 copies of one idea
TOP = ROB.drop_duplicates(["family", "tf", "params"]).head(50)
rng = np.random.default_rng(7)
TARGET = 9.0


def daily_series(row) -> pd.Series:
    tr = pd.read_csv(os.path.join("gold_research_trades", row.trades_file), parse_dates=["time", "exit_time"])
    days = pd.bdate_range(row.data_from, row.data_to)
    return tr.groupby(tr.exit_time.dt.normalize()).pnl.sum().reindex(days, fill_value=0.0)


def mc_ruin(d: pd.Series, scale: float, acct: float, n_days=60, sims=3000) -> tuple[float, float]:
    v = d.to_numpy() * scale
    paths = rng.choice(v, size=(sims, n_days), replace=True).cumsum(axis=1)
    ruin = (paths.min(axis=1) <= -acct / 2).mean()
    return round(ruin * 100, 1), round(float(np.median(paths[:, -1])), 0)


def size_rows(name, d: pd.Series, per_day_conservative: float, base: dict) -> list[dict]:
    out = []
    eq = d.cumsum(); dd01 = float((eq - eq.cummax()).min()); worst01 = float(d.min())
    for acct in (200, 500):
        lots_target = 0.01 * TARGET / per_day_conservative if per_day_conservative > 0 else np.nan
        sc = lots_target / 0.01
        safe_sc = (0.25 * acct) / abs(dd01) if dd01 < 0 else 50
        safe_lots = np.floor(safe_sc) * 0.01            # 0 = too risky even at the smallest lot
        ruin_t, med_t = mc_ruin(d, sc, acct)
        ruin_1, _ = mc_ruin(d, 1.0, acct)
        ruin_s = mc_ruin(d, safe_lots / 0.01, acct)[0] if safe_lots > 0 else np.nan
        out.append(dict(base, bot=name, account=acct,
                        per_day_001=round(per_day_conservative, 2), worst_day_001=round(worst01, 0), max_dd_001=round(dd01, 0),
                        max_dd_001_pct=round(dd01 / acct * 100, 0), ruin_pct_001=ruin_1,
                        lots_for_9_day=round(lots_target, 3), worst_day_at_that=round(worst01 * sc, 0),
                        max_dd_at_that=round(dd01 * sc, 0), max_dd_pct=round(dd01 * sc / acct * 100, 0),
                        ruin_pct_60d=ruin_t, median_60d=med_t,
                        safe_lots=round(safe_lots, 2), per_day_at_safe=round(per_day_conservative * safe_lots / 0.01, 2),
                        safe_ruin_pct_60d=ruin_s))
    return out


rows, series = [], {}
for _, r in TOP.iterrows():
    d = daily_series(r)
    name = f"{r.family} {r.tf} {r.params} {r.exit} {r.session}"
    series[name] = (d, r)
    rows += size_rows(name, d, r.score, dict(family=r.family, tf=r.tf, tune_day=r.tune_per_day, test_day=r.test_per_day,
                                             trades_day=r.all_trades_day, win=r.all_win, pf=r.all_pf, thirds=r.thirds))

# portfolio: best variant of up to 4 different families that share the same timeframe/data span
port_rows = []
for tf in ("M15", "M5", "M1"):
    picks = [(n, d, r) for n, (d, r) in series.items() if r.tf == tf]
    fams, chosen = set(), []
    for n, d, r in picks:
        if r.family not in fams:
            fams.add(r.family); chosen.append((n, d, r))
        if len(chosen) == 4:
            break
    if len(chosen) >= 2:
        d = sum(x[1] for x in chosen)
        cons = min(sum(x[2].tune_per_day for x in chosen), sum(x[2].test_per_day for x in chosen))
        port_rows += size_rows(f"PORTFOLIO {tf}: " + " + ".join(x[2].family for x in chosen), d, cons,
                               dict(family="portfolio", tf=tf, tune_day=sum(x[2].tune_per_day for x in chosen),
                                    test_day=sum(x[2].test_per_day for x in chosen),
                                    trades_day=sum(x[2].all_trades_day for x in chosen), win=np.nan, pf=np.nan, thirds=""))

S = pd.DataFrame(port_rows + rows)
S.to_csv("gold_sizing.csv", index=False)
print(f"{len(R)} runs, {len(R[(R.tune_per_day > 0) & (R.test_per_day > 0)])} positive in tune+test, "
      f"{len(ROB)} robust (all thirds positive, PF>=1.1, >=0.3 trades/day), {len(TOP)} distinct ideas sized\n")
pd.set_option("display.width", 250)
for acct in (200, 500):
    print(f"\n=== ${acct} account ===")
    print(S[S.account == acct].head(15)[["bot", "per_day_001", "worst_day_001", "max_dd_001", "ruin_pct_001", "lots_for_9_day",
                                         "max_dd_pct", "ruin_pct_60d", "safe_lots", "per_day_at_safe"]].to_string(index=False))

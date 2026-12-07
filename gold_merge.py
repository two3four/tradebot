"""Step 3 of the gold research: MERGE setups, the way multi-strategy bots do.

1. Confluence pairs: setup A fires and setup B pointed the same way within the last 3 bars (A and B from the
   best robust setups on the same timeframe). Every pair is swept over all exits and sessions.
2. Voting: trade when at least 2 (or 3) of the top setups agree within 3 bars.
3. Portfolios: several robust single setups run side by side as separate bots (greedy pick that maximises
   the weaker half's profit per unit of max drawdown).
Same rules as gold_research.py: fill next bar open, real bar spread, SL first when SL and TP share a bar,
tune = first 60%, test = last 40%, plus the 'all three thirds positive' check. Writes gold_merge_results.csv
and gold_merge_portfolios.csv.
"""
from __future__ import annotations

import ast, copy, itertools, os, sys, time
sys.path.insert(0, os.getcwd())
import numpy as np
import pandas as pd
import gold_research as g
from backtest import load_csv, run

R = pd.read_csv("gold_research_results.csv")
ROB = R[(R.tune_per_day > 0) & (R.test_per_day > 0) & (R.thirds_positive == 3) & (R.test_trades_day >= 0.3)
        & (R.all_pf >= 1.1)].copy()
ROB["score"] = ROB[["tune_per_day", "test_per_day"]].min(axis=1)
FN = {fam: fn for fam, fn, _, _ in g.FAMILIES}
EXITS = g.EXITS
TOP_PER_TF = 8
WINDOW = 3
FILES = {"M1": "data/XAUUSDm_M1.csv", "M5": "data/XAUUSDm_M5_long.csv", "M15": "data/XAUUSDm_M15_long.csv"}


def evaluate(sig, tf, e, label, kind):
    rows = []
    cut_time = e.time.iloc[int(len(e) * 0.6)]
    cuts = [e.time.iloc[0], e.time.iloc[len(e) // 3], e.time.iloc[2 * len(e) // 3], e.time.iloc[-1]]
    for (xname, slm, rr, be, trail, hold), (sname, sess) in itertools.product(EXITS, g.SESSIONS.items()):
        cfg = copy.deepcopy(g.base)
        cfg["symbol"].update(entry_timeframe=tf, trend_timeframe="H1" if g.TREND_TF[tf] == 3600 else "H4")
        cfg["strategy"].update(sl_atr_mult=slm, rr=rr)
        cfg["risk"].update(breakeven_at_r=be, trail_atr_mult=trail, max_hold_minutes=hold * g.TF_SEC[tf] // 60)
        cfg["session"].update(sess)
        tr, _ = run(cfg, sig, sig)
        row = dict(kind=kind, combo=label, tf=tf, exit=xname, session=sname)
        if not tr.empty:
            tr["exit_time"] = pd.to_datetime(tr.exit_time)
        for part, sel, d0, d1 in (("tune", lambda x: x.time < cut_time, e.time.iloc[0], cut_time),
                                  ("test", lambda x: x.time >= cut_time, cut_time, e.time.iloc[-1])):
            sub = tr[sel(tr)] if not tr.empty else tr
            row.update({f"{part}_{k}": v for k, v in g.stats(sub, d0, d1).items()})
        row.update({f"all_{k}": v for k, v in g.stats(tr, e.time.iloc[0], e.time.iloc[-1]).items()})
        th = [g.stats(tr[(tr.time >= a) & (tr.time < b)] if not tr.empty else tr, a, b)["per_day"]
              for a, b in zip(cuts, cuts[1:])]
        row["thirds"] = "/".join(f"{x:+.2f}" for x in th); row["thirds_positive"] = sum(x > 0 for x in th)
        rows.append(row)
    return rows


def recent(s: pd.Series, d: int) -> pd.Series:
    """True where s pointed direction d on this bar or any of the previous WINDOW-1 bars."""
    return (s == d).astype(int).rolling(WINDOW, min_periods=1).max().astype(bool)


def confluence_and_votes():
    rows, t0 = [], time.time()
    for tf in ("M5", "M15", "M1"):
        raw = load_csv(FILES[tf]); e = g.prep(raw, tf)
        picks = ROB[ROB.tf == tf].sort_values("score", ascending=False).drop_duplicates("family").head(TOP_PER_TF)
        sigs = {}
        for _, r in picks.iterrows():
            sigs[f"{r.family} {r.params}"] = FN[r.family](e, raw, tf, *ast.literal_eval(r.params)).signal.reset_index(drop=True)
        print(f"{tf}: {len(sigs)} setups to merge: {list(sigs)}", flush=True)
        names = list(sigs)
        for a, b in itertools.combinations(names, 2):
            sa, sb = sigs[a], sigs[b]
            long_ = ((sa == 1) & recent(sb, 1)) | ((sb == 1) & recent(sa, 1))
            short_ = ((sa == -1) & recent(sb, -1)) | ((sb == -1) & recent(sa, -1))
            if int(long_.sum() + short_.sum()) < 30:
                continue
            sig = g.finish(e, long_.to_numpy() & ~short_.to_numpy(), short_.to_numpy() & ~long_.to_numpy())
            rows += evaluate(sig, tf, e, f"{a} + {b}", "pair")
            print(f"  pair done {a} + {b}  ({time.time() - t0:.0f}s)", flush=True)
        if len(names) >= 3:
            for need in (2, 3):
                up = sum(recent(s, 1).astype(int) for s in sigs.values()) >= need
                dn = sum(recent(s, -1).astype(int) for s in sigs.values()) >= need
                fresh_up = up & ~up.shift(fill_value=False); fresh_dn = dn & ~dn.shift(fill_value=False)
                sig = g.finish(e, (fresh_up & ~fresh_dn).to_numpy(), (fresh_dn & ~fresh_up).to_numpy())
                rows += evaluate(sig, tf, e, f"vote {need} of top {len(names)} {tf}", "vote")
        pd.DataFrame(rows).to_csv("gold_merge_results.csv", index=False)
    return pd.DataFrame(rows)


def portfolios(tfs, tag):
    """Greedy multi-bot portfolios from robust single setups that have saved trade lists."""
    cand = ROB[ROB.trades_file.notna() & ROB.tf.isin(tfs)].sort_values("score", ascending=False).drop_duplicates(["family", "tf", "params"]).head(40)
    span = (pd.Timestamp(cand.data_from.max()), pd.Timestamp(cand.data_to.min()))   # common date range
    days = pd.bdate_range(*span)
    series = {}
    for _, r in cand.iterrows():
        tr = pd.read_csv(os.path.join(g.TR_DIR, r.trades_file), parse_dates=["time", "exit_time"])
        series[f"{r.family} {r.tf} {r.params} {r.exit} {r.session}"] = (
            tr.groupby(tr.exit_time.dt.normalize()).pnl.sum().reindex(days, fill_value=0.0))
    cut = days[int(len(days) * 0.6)]

    def grade(names):
        d = sum(series[n] for n in names)
        eq = d.cumsum(); dd = float((eq - eq.cummax()).min())
        tune, test = d[d.index < cut].mean(), d[d.index >= cut].mean()
        return dict(per_day_weaker=round(min(tune, test), 2), tune_day=round(tune, 2), test_day=round(test, 2),
                    worst_day=round(float(d.min()), 1), max_dd=round(dd, 1),
                    up_days_pct=round(float((d > 0).mean() * 100)), score=min(tune, test) / max(1.0, -dd) * 100)

    out = []
    for size in (2, 3, 4, 5, 6):
        chosen = []
        for _ in range(size):
            best = max((n for n in series if n not in chosen), key=lambda n: grade(chosen + [n])["score"])
            chosen.append(best)
        out.append(dict(group=tag, bots=len(chosen), members=" | ".join(chosen), data_from=str(span[0].date()),
                        data_to=str(span[1].date()), **grade(chosen)))
        print(out[-1], flush=True)
    return out


if __name__ == "__main__":
    print(f"{len(ROB)} robust single setups to draw from", flush=True)
    df = confluence_and_votes()
    ok = df[(df.tune_per_day > 0) & (df.test_per_day > 0) & (df.thirds_positive == 3) & (df.all_pf >= 1.1)].copy()
    ok["score"] = ok[["tune_per_day", "test_per_day"]].min(axis=1)
    print(f"\nmerged runs: {len(df)}, robust: {len(ok)}")
    pd.set_option("display.width", 250)
    print(ok.sort_values("score", ascending=False).head(25)[["kind", "combo", "tf", "exit", "session", "tune_per_day",
          "test_per_day", "test_trades_day", "all_win", "all_worst_day", "all_max_dd"]].to_string(index=False))
    P = portfolios(("M5", "M15"), "M5+M15, 8 months") + portfolios(("M1", "M5", "M15"), "incl. M1, recent ~70 days")
    pd.DataFrame(P).to_csv("gold_merge_portfolios.csv", index=False)

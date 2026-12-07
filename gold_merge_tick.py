"""Tick-replay check (real bid/ask, Nov 16 - Dec 4) of the best merged setups and the portfolio members,
compared with the bar backtest over the same weeks. Writes gold_merge_tick.csv."""
import ast, copy, os, sys
sys.path.insert(0, os.getcwd())
import numpy as np
import pandas as pd
import gold_research as g
import gold_merge as gm
from gold_tick_verify import tick_sim, T0, T1, FILES
from backtest import load_csv, run

data = {tf: load_csv(f) for tf, f in FILES.items()}
E = {tf: g.prep(df, tf) for tf, df in data.items()}
DAYS = np.busday_count(pd.Timestamp(T0, unit="s").date(), pd.Timestamp(T1, unit="s").date())
EX = {x[0]: x[1:] for x in g.EXITS}


def single(fam, tf, params):
    return g.FAMILIES_FN[fam](E[tf], data[tf], tf, *ast.literal_eval(params))


g.FAMILIES_FN = {f: fn for f, fn, _, _ in g.FAMILIES}


def merged_signal(kind, combo, tf):
    e = E[tf]
    picks = gm.ROB[gm.ROB.tf == tf].sort_values("score", ascending=False).drop_duplicates("family").head(gm.TOP_PER_TF)
    sigs = {f"{r.family} {r.params}": single(r.family, tf, r.params).signal.reset_index(drop=True) for _, r in picks.iterrows()}
    if kind == "pair":
        a, b = combo.split(" + ")
        sa, sb = sigs[a], sigs[b]
        L = ((sa == 1) & gm.recent(sb, 1)) | ((sb == 1) & gm.recent(sa, 1))
        S = ((sa == -1) & gm.recent(sb, -1)) | ((sb == -1) & gm.recent(sa, -1))
        return g.finish(e, (L & ~S).to_numpy(), (S & ~L).to_numpy())
    need = int(combo.split()[1])
    up = sum(gm.recent(s, 1).astype(int) for s in sigs.values()) >= need
    dn = sum(gm.recent(s, -1).astype(int) for s in sigs.values()) >= need
    fu, fd = up & ~up.shift(fill_value=False), dn & ~dn.shift(fill_value=False)
    return g.finish(e, (fu & ~fd).to_numpy(), (fd & ~fu).to_numpy())


def check(name, sig, tf, exit_name, session):
    sess = g.SESSIONS[session]
    tk = tick_sim(sig, tf, exit_name, sess)
    cfg = copy.deepcopy(g.base); slm, rr, be, trail, hold = EX[exit_name]
    cfg["strategy"].update(sl_atr_mult=slm, rr=rr)
    cfg["risk"].update(breakeven_at_r=be, trail_atr_mult=trail, max_hold_minutes=hold * g.TF_SEC[tf] // 60)
    cfg["session"].update(sess); cfg["symbol"].update(entry_timeframe=tf, trend_timeframe="H1")
    tr, _ = run(cfg, sig, sig)
    t = pd.to_datetime(tr.time) if not tr.empty else pd.Series(dtype="datetime64[ns]")
    bar = tr[(t >= pd.Timestamp(T0, unit="s")) & (t <= pd.Timestamp(T1, unit="s"))] if not tr.empty else tr
    pn = np.array([x[1] for x in tk])
    row = dict(setup=name, bar_per_day=round(bar.pnl.sum() / DAYS, 2) if len(bar) else 0.0, bar_trades=len(bar),
               tick_per_day=round(pn.sum() / DAYS, 2) if len(pn) else 0.0, tick_trades=len(pn),
               tick_win=round((pn > 0).mean() * 100) if len(pn) else 0)
    print(row, flush=True)
    return row, pd.Series(pn, index=pd.to_datetime([x[0] for x in tk], unit="s"))


rows, daily = [], {}
M = pd.read_csv("gold_merge_results.csv")
ok = M[(M.tune_per_day > 0) & (M.test_per_day > 0) & (M.thirds_positive == 3) & (M.all_pf >= 1.1)].copy()
ok["score"] = ok[["tune_per_day", "test_per_day"]].min(axis=1)
for _, r in ok.sort_values("score", ascending=False).head(10).iterrows():
    row, s = check(f"{r.kind}: {r.combo} | {r.exit} {r.session}", merged_signal(r.kind, r.combo, r.tf), r.tf, r.exit, r.session)
    rows.append(row)

P = pd.read_csv("gold_merge_portfolios.csv")
members = set()
for m in P.members:
    members.update(m.split(" | "))
R = pd.read_csv("gold_research_results.csv")
for m in sorted(members):
    r = R[(R.family + " " + R.tf + " " + R.params + " " + R.exit + " " + R.session) == m].iloc[0]
    row, s = check("single: " + m, single(r.family, r.tf, r.params), r.tf, r.exit, r.session)
    rows.append(row); daily[m] = s
for _, p in P.iterrows():
    tot = sum(daily[m].sum() for m in p.members.split(" | "))
    rows.append(dict(setup=f"PORTFOLIO {p.group} x{p.bots}", tick_per_day=round(tot / DAYS, 2),
                     bar_per_day=None, bar_trades=None, tick_trades=None, tick_win=None))
    print(rows[-1], flush=True)
pd.DataFrame(rows).to_csv("gold_merge_tick.csv", index=False)

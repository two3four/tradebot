"""Tick-replay check of the best gold setups (real bid/ask ticks, Nov 16 - Dec 4).

Signals come from the same bar functions as gold_research.py; each trade is then replayed tick by tick:
entry at the first tick after the signal bar closes (ask for buys, bid for sells), exits on the real
bid (buys) / ask (sells): stop = sl x ATR, target = rr x stop, breakeven / trailing / time stop as in the
setup. One trade at a time. Compared against the bar backtest over exactly the same weeks.
"""
from __future__ import annotations

import ast, copy, sys, os
sys.path.insert(0, os.getcwd())
import numpy as np
import pandas as pd
import gold_research as g
from settings import in_session
from backtest import load_csv, run

ticks = pd.read_csv("data/XAUUSDm_ticks.csv.gz")
T = ticks.time_msc.to_numpy() / 1000.0; BID = ticks.bid.to_numpy(); ASK = ticks.ask.to_numpy()
T0, T1 = T[0], T[-1]
FILES = {"M1": "data/XAUUSDm_M1.csv", "M5": "data/XAUUSDm_M5_long.csv", "M15": "data/XAUUSDm_M15_long.csv"}
FN = {fam: fn for fam, fn, _, _ in g.FAMILIES}
EX = {x[0]: x[1:] for x in g.EXITS}
SESS = g.SESSIONS


def tick_sim(sig, tf, exit_name, sess):
    slm, rr, be, trail, hold = EX[exit_name]
    sec = g.TF_SEC[tf]
    t = (sig.time.astype("int64") // 10**9).to_numpy() if sig.time.dtype == "datetime64[ns]" else np.array([int(x.timestamp()) for x in sig.time])
    s, a = sig.signal.to_numpy(), sig.atr.to_numpy()
    res, busy = [], 0
    for i in np.nonzero(s)[0]:
        t0 = t[i] + sec
        if t0 < T0 or t0 > T1 - 60 or t0 < busy:
            continue
        if not in_session(pd.Timestamp(t0, unit="s").to_pydatetime(), sess):
            continue
        d = int(s[i]); R = a[i] * slm
        k = np.searchsorted(T, t0)
        px = ASK[k] if d == 1 else BID[k]
        end = np.searchsorted(T, t0 + (hold * sec if hold else 3 * 86400))
        mv = ((BID if d == 1 else ASK)[k:end] - px) * d
        if not len(mv):
            continue
        best = np.maximum.accumulate(mv)
        sl = np.full(len(mv), -R)
        if be > 0:
            sl = np.where(best >= be * R, 0.1, sl)
        if trail > 0:
            sl = np.where(best >= be * R, np.maximum(sl, best - trail * a[i]), sl)
        hs = np.nonzero(mv <= sl)[0]; ht = np.nonzero(mv >= rr * R)[0]
        x1 = ht[0] if len(ht) else 10**12; x2 = hs[0] if len(hs) else 10**12
        if x1 == x2 == 10**12: j, out = len(mv) - 1, mv[-1]
        elif x1 < x2: j, out = x1, mv[x1]
        else: j, out = x2, mv[x2]
        res.append((t0, out)); busy = T[min(k + j, len(T) - 1)] + 1
    return res


def main():
    S = pd.read_csv("gold_sizing.csv")
    singles = S[(S.family != "portfolio") & (S.account == 500)].head(15)
    R = pd.read_csv("gold_research_results.csv")
    data = {tf: load_csv(f) for tf, f in FILES.items()}
    prepped = {tf: g.prep(df, tf) for tf, df in data.items()}
    days = np.busday_count(pd.Timestamp(T0, unit="s").date(), pd.Timestamp(T1, unit="s").date())
    rows = []
    for _, srow in singles.iterrows():
        r = R[(R.family + " " + R.tf + " " + R.params + " " + R.exit + " " + R.session) == srow.bot].iloc[0]
        tf, prm = r.tf, ast.literal_eval(r.params)
        sig = FN[r.family](prepped[tf], data[tf], tf, *prm)
        tk = tick_sim(sig, tf, r.exit, SESS[r.session])
        cfg = copy.deepcopy(g.base); slm, rr, be, trail, hold = EX[r.exit]
        cfg["strategy"].update(sl_atr_mult=slm, rr=rr)
        cfg["risk"].update(breakeven_at_r=be, trail_atr_mult=trail, max_hold_minutes=hold * g.TF_SEC[tf] // 60)
        cfg["session"].update(SESS[r.session])
        cfg["symbol"].update(entry_timeframe=tf, trend_timeframe="H1")
        tr, _ = run(cfg, sig, sig)
        bar = tr[(pd.to_datetime(tr.time) >= pd.Timestamp(T0, unit="s")) & (pd.to_datetime(tr.time) <= pd.Timestamp(T1, unit="s"))] if not tr.empty else tr
        pn = np.array([x[1] for x in tk])
        rows.append(dict(bot=srow.bot, bar_per_day=round(bar.pnl.sum() / days, 2) if len(bar) else 0.0, bar_trades=len(bar),
                         tick_per_day=round(pn.sum() / days, 2) if len(pn) else 0.0, tick_trades=len(pn),
                         tick_win=round((pn > 0).mean() * 100) if len(pn) else 0))
        print(rows[-1], flush=True)
    out = pd.DataFrame(rows); out.to_csv("gold_tick_verify.csv", index=False)
    print(); print(out.to_string(index=False))


if __name__ == "__main__":
    main()


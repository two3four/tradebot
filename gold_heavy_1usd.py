"""Gold heavy-candle attack with a fixed +$1 exit, tick-exact on real XAUUSDm ticks (0.01 lot = $1 per $1 move).

Two entry ideas, both in the candle's direction, one trade at a time:
  closed : a 1-min candle just CLOSED with body >= k x median body of the last 60 candles (and body >= 60% of range)
  live   : the CURRENT minute has already moved >= M dollars from its open (enter immediately, once per minute)
Exit: +$1 profit (after spread) / -$S loss / 10-min time stop.  First 60% of days = tune, last 40% = test."""
import itertools
import numpy as np
import pandas as pd
import sys
TP = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0

df = pd.read_csv("data/XAUUSDm_ticks.csv.gz")
T = df.time_msc.to_numpy() / 1000.0
BID = df.bid.to_numpy(); ASK = df.ask.to_numpy()
SPLIT = T[0] + (T[-1] - T[0]) * 0.6
days_all = (T[-1] - T[0]) / 86400 * 5 / 7          # trading days (gold shuts at weekends)
DAYS = {"tune": days_all * 0.6, "test": days_all * 0.4}

s = pd.Series(BID, index=pd.to_datetime(T, unit="s"))
bars = s.resample("1min").ohlc().dropna()
bt = (bars.index.astype("int64") // 10**9).to_numpy() if bars.index.dtype == "datetime64[ns]" else np.array([int(x.timestamp()) for x in bars.index])
o, h, l, c = (bars[x].to_numpy() for x in ("open", "high", "low", "close"))
body = c - o
med = pd.Series(np.abs(body)).rolling(60).median().shift().to_numpy()


def closed_entries(k):
    ok = (np.abs(body) >= k * med) & (np.abs(body) >= 0.6 * (h - l)) & (med > 0)
    return [(bt[i] + 60, 1 if body[i] > 0 else -1) for i in np.nonzero(ok)[0]]


def live_entries(M):
    out = []
    minute = (T // 60).astype(np.int64)
    starts = np.r_[0, np.nonzero(np.diff(minute))[0] + 1]
    ends = np.r_[starts[1:], len(T)]
    for a, b in zip(starts, ends):
        mv = BID[a:b] - BID[a]
        hit = np.nonzero(np.abs(mv) >= M)[0]
        if len(hit):
            j = a + hit[0]
            out.append((T[j] + 0.001, 1 if mv[hit[0]] > 0 else -1))
    return out


def sim(ent, tp, sl, max_hold=600):
    res, busy = [], -1
    for t0, d in ent:
        if t0 < busy:
            continue
        i = np.searchsorted(T, t0)
        if i >= len(T) - 1:
            break
        px = ASK[i] if d == 1 else BID[i]
        j = min(np.searchsorted(T, t0 + max_hold), len(T))
        mv = ((BID if d == 1 else ASK)[i:j] - px) * d       # $ P/L at 0.01 lot
        if not len(mv):
            continue
        ht = np.nonzero(mv >= tp)[0]; hs = np.nonzero(mv <= -sl)[0]
        a = ht[0] if len(ht) else 10**12; z = hs[0] if len(hs) else 10**12
        if a == z == 10**12: k, out = len(mv) - 1, mv[-1]
        elif a < z: k, out = a, mv[a]
        else: k, out = z, mv[z]
        res.append((t0, out)); busy = T[min(i + k, len(T) - 1)] + 1
    return res


rows = []
for kind, params in (("closed", (2, 3, 4, 5)), ("live", (2.0, 3.0, 4.0, 6.0))):
    for prm in params:
        ent = closed_entries(prm) if kind == "closed" else live_entries(prm)
        for sl in (1.0, 2.0, 3.0, 5.0):
            r = sim(ent, TP, sl)
            row = dict(entry=kind, heavy=prm, stop_usd=sl)
            for part, sel in (("tune", lambda t: t < SPLIT), ("test", lambda t: t >= SPLIT)):
                pn = np.array([x[1] for x in r if sel(x[0])])
                row[f"{part}_$day"] = round(pn.sum() / DAYS[part], 2) if len(pn) else 0
                row[f"{part}_tr_day"] = round(len(pn) / DAYS[part], 1)
                row[f"{part}_win%"] = round((pn > 0).mean() * 100) if len(pn) else 0
                if len(pn):
                    daily = pd.Series(pn, index=pd.to_datetime([x[0] for x in r if sel(x[0])], unit="s")).resample("1D").sum()
                    row[f"{part}_worst"] = round(daily[daily != 0].min(), 1)
            rows.append(row)
out = pd.DataFrame(rows)
out.to_csv(f"tune_gold_heavy_{TP}usd.csv", index=False)
print(f"{pd.to_datetime(T[0], unit='s'):%Y-%m-%d} .. {pd.to_datetime(T[-1], unit='s'):%Y-%m-%d}, median spread ${np.median(ASK - BID):.2f}")
print(f"Profitable in BOTH periods: {((out['tune_$day'] > 0) & (out['test_$day'] > 0)).sum()} / {len(out)}\n")
print(out.sort_values("tune_$day", ascending=False).to_string(index=False))


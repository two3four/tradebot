"""Seconds-scalping lab v2: every setup x filter x exit x session window, on 3 weeks of real Exness ticks.

Usage: python seconds_lab2.py SYMBOL   (reads data/SYMBOL_ticks3w.csv.gz, writes lab2_SYMBOL.csv)

Fills: buy at ask / sell at bid every second, exits on the opposite side, stop checked first. One trade at a
time, 10 s cooldown, 60-min safety cap. P/L in $ for 0.01 lot (converted with MT5's own profit calculator).
Extra cost column: slippage of 25% of the median spread on entry AND exit (real-money fills).
Honest check: a combination must be profitable in week 1 AND week 2; week 3 is never used for choosing.
"""
from __future__ import annotations
import sys, time
import numpy as np, pandas as pd
import MetaTrader5 as mt5

SYM = sys.argv[1]
t0 = time.time()
mt5.initialize()
info = mt5.symbol_info(SYM)
tk = pd.read_csv(f"data/{SYM}_ticks3w.csv.gz")
tk = tk[(tk.ask > tk.bid) & (tk.bid > 0)].sort_values("time_msc").reset_index(drop=True)
mid_px = float(tk.bid.iloc[-1])
USD = abs(mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, SYM, 0.01, mid_px, mid_px + 1.0) or 0)   # $ per 1.0 price move, 0.01 lot
mt5.shutdown()
tk["s"] = (tk.time_msc // 1000).astype(np.int64)
S0, S1 = int(tk.s.iloc[0]), int(tk.s.iloc[-1])
sec = np.arange(S0, S1 + 1); N = len(sec)
g = tk.groupby("s")
f = lambda x: x.reindex(sec)
bid_hi, bid_lo = f(g.bid.max()).ffill().to_numpy(), f(g.bid.min()).ffill().to_numpy()
ask_hi, ask_lo = f(g.ask.max()).ffill().to_numpy(), f(g.ask.min()).ffill().to_numpy()
bid = f(g.bid.last()).ffill().to_numpy(); ask = f(g.ask.last()).ffill().to_numpy()
nt = f(g.size()).fillna(0).to_numpy()
dd_ = np.sign(np.diff(tk.bid.to_numpy(), prepend=tk.bid.iloc[0]))
tk["up"], tk["dn"] = dd_ > 0, dd_ < 0
up = f(tk.groupby("s").up.sum()).fillna(0).to_numpy(); dn = f(tk.groupby("s").dn.sum()).fillna(0).to_numpy()
spread = ask - bid
MED_SPREAD = float(np.median(tk.ask - tk.bid))
print(f"{SYM}: {len(tk):,} ticks, {N/86400:.1f} days, ${USD:.4f} per 1.0 move at 0.01 lot, median spread {MED_SPREAD:g} "
      f"(${MED_SPREAD*USD:.3f}) ({time.time()-t0:.0f}s)", flush=True)

ser = pd.Series
def rsum(a, w): return ser(a).rolling(w, min_periods=1).sum().to_numpy()
F = {}
for w in (10, 30):
    u, d = rsum(up, w), rsum(dn, w)
    F[f"imb{w}"] = (u - d) / np.maximum(u + d, 1)
F["speed"] = rsum(nt, 10) / np.maximum(ser(rsum(nt, 10)).rolling(3600, min_periods=60).median().to_numpy(), 1)
px = ser(bid)
for w in (15, 60, 300):
    F[f"ema{w}"] = px.ewm(span=w, adjust=False).mean().to_numpy()
mi = np.arange(N) // 60
m1 = px.groupby(mi); c1, h1m, l1m = m1.last(), m1.max(), m1.min()
tr1 = np.maximum(h1m - l1m, np.maximum((h1m - c1.shift()).abs(), (l1m - c1.shift()).abs()))
atr1 = tr1.rolling(14).mean()
def per_sec(sr): return sr.shift(1).reindex(mi).to_numpy()
F["atr1"] = per_sec(atr1); F["atr_reg"] = per_sec(atr1 / atr1.rolling(240).mean())
mid20, sd20 = c1.rolling(20).mean(), c1.rolling(20).std()
F["bbz"] = (bid - per_sec(mid20)) / per_sec(sd20)
q = px.groupby(np.arange(N) // 15).last(); dq = q.diff()
rsi15 = 100 - 100 / (1 + dq.clip(lower=0).rolling(14).mean() / (-dq.clip(upper=0)).rolling(14).mean())
F["rsi15"] = rsi15.shift(1).reindex(np.arange(N) // 15).to_numpy()
F["hi60"] = ser(bid_hi).shift(1).rolling(60).max().to_numpy(); F["lo60"] = ser(bid_lo).shift(1).rolling(60).min().to_numpy()
F["mv10"] = bid - ser(bid).shift(10).to_numpy()
F["spr_ok"] = spread <= ser(spread).rolling(3600, min_periods=60).median().to_numpy() * 1.2
ts = pd.to_datetime(sec, unit="s")
HOUR = ts.hour.to_numpy(); MINUTE = HOUR * 60 + ts.minute.to_numpy(); DAY = ts.normalize()
# opening range: high/low of the first 15 minutes after a session open (London 07:00, NY 13:30 UTC)
for name, om in (("ldn", 7 * 60), ("ny", 13 * 60 + 30)):
    orh = np.full(N, np.nan); orl = np.full(N, np.nan)
    df = pd.DataFrame({"d": DAY, "m": MINUTE, "h": bid_hi, "l": bid_lo})
    win = df[(df.m >= om) & (df.m < om + 15)].groupby("d").agg(h=("h", "max"), l=("l", "min"))
    act = (MINUTE >= om + 15) & (MINUTE < om + 120)
    hmap = win.h.reindex(DAY).to_numpy(); lmap = win.l.reindex(DAY).to_numpy()
    orh[act], orl[act] = hmap[act], lmap[act]
    F[f"orh_{name}"], F[f"orl_{name}"] = orh, orl
print(f"features ready ({time.time()-t0:.0f}s)", flush=True)


def setup(name, p):
    a = F
    if name == "momentum_burst":
        k = a[f"imb{p['w']}"]; L = (k > p["th"]) & (a["speed"] > p["spd"]); S = (k < -p["th"]) & (a["speed"] > p["spd"])
    elif name == "micro_pullback":
        L = (a["ema60"] > a["ema300"]) & (bid < a["ema15"]) & (a["imb10"] > p["th"])
        S = (a["ema60"] < a["ema300"]) & (bid > a["ema15"]) & (a["imb10"] < -p["th"])
    elif name == "bb_fade":
        L = (a["bbz"] < -p["z"]) & (a["imb10"] > 0); S = (a["bbz"] > p["z"]) & (a["imb10"] < 0)
    elif name == "range_breakout":
        L = (bid > a["hi60"]) & (a["speed"] > p["spd"]); S = (bid < a["lo60"]) & (a["speed"] > p["spd"])
    elif name == "ema_cross":                 # 15 s EMA crosses the 60 s EMA, in the 300 s direction
        x = np.sign(a["ema15"] - a["ema60"]); cr = np.diff(x, prepend=x[0])
        L = (cr > 0) & (a["ema60"] > a["ema300"]) & (a["imb10"] > p["th"])
        S = (cr < 0) & (a["ema60"] < a["ema300"]) & (a["imb10"] < -p["th"])
    elif name == "rsi15_extreme":             # RSI on 15-second bars at an extreme, ticks turning back
        L = (a["rsi15"] < p["lo"]) & (a["imb10"] > 0); S = (a["rsi15"] > 100 - p["lo"]) & (a["imb10"] < 0)
    elif name == "opening_range":             # break of the first 15 minutes of London / New York
        h, l = a[f"orh_{p['s']}"], a[f"orl_{p['s']}"]
        L = (bid > h) & (a["imb10"] > 0); S = (bid < l) & (a["imb10"] < 0)
    elif name == "spike_fade":                # 10-second move > k x 1-min ATR on a fast tape -> fade it
        big = np.abs(a["mv10"]) > p["k"] * a["atr1"]
        L = big & (a["mv10"] < 0) & (a["speed"] > 2); S = big & (a["mv10"] > 0) & (a["speed"] > 2)
    return np.nan_to_num(L).astype(bool), np.nan_to_num(S).astype(bool)


GRID = {"momentum_burst": [dict(w=w, th=th, spd=s) for w in (10, 30) for th in (0.4, 0.6) for s in (1.5, 2.5)],
        "micro_pullback": [dict(th=th) for th in (0.2, 0.4)],
        "bb_fade": [dict(z=z) for z in (2.0, 2.5, 3.0)],
        "range_breakout": [dict(spd=s) for s in (1.0, 2.0, 3.0)],
        "ema_cross": [dict(th=th) for th in (0.0, 0.3)],
        "rsi15_extreme": [dict(lo=lo) for lo in (15, 25)],
        "opening_range": [dict(s=s) for s in ("ldn", "ny")],
        "spike_fade": [dict(k=k) for k in (1.5, 2.5)]}
FILTERS = {"none": np.ones(N, bool), "spread": F["spr_ok"],
           "spread+normal_vol": F["spr_ok"] & (F["atr_reg"] > 0.7) & (F["atr_reg"] < 1.5)}
EXITS = [(0.5, 1.0), (1.0, 1.0), (1.0, 2.0), (2.0, 2.0), (2.0, 1.0), (3.0, 3.0)]
SESSIONS = {"all": range(0, 24), "asia 00-07": range(0, 7), "london 07-12": range(7, 12), "ny 12-17": range(12, 17),
            "overlap 12-16": range(12, 16), "late 17-21": range(17, 21)}
SLIP = 0.25 * MED_SPREAD          # per side, price units
OK = np.isfinite(F["atr1"]) & (F["atr1"] > 0)
WEEK = ((sec - S0) // (7 * 86400)).clip(0, 2)


def simulate(L, S, sl_m, tp_m, cap=3600, cool=10):
    sig = np.where(L & OK, 1, np.where(S & OK, -1, 0))
    rows = []; free = 0
    for i in np.flatnonzero(sig):
        if i < free or i + 2 >= N:
            continue
        d = sig[i]; j = i + 1; e = ask[j] if d == 1 else bid[j]; a = F["atr1"][i]
        sl, tp = e - d * sl_m * a, e + d * tp_m * a; k1 = min(N, j + cap)
        if d == 1:
            hs = np.flatnonzero(bid_lo[j:k1] <= sl); ht = np.flatnonzero(bid_hi[j:k1] >= tp)
        else:
            hs = np.flatnonzero(ask_hi[j:k1] >= sl); ht = np.flatnonzero(ask_lo[j:k1] <= tp)
        a1 = hs[0] if len(hs) else 10**9; b1 = ht[0] if len(ht) else 10**9
        if a1 == b1 == 10**9:
            k = k1 - 1; x = bid[k] if d == 1 else ask[k]
        elif a1 <= b1:
            k = j + a1; x = sl
        else:
            k = j + b1; x = tp
        rows.append((i, (x - e) * d, k - j)); free = k + cool
    return rows


out = []
for name, plist in GRID.items():
    for p in plist:
        L0, S0_ = setup(name, p)
        for fname, m in FILTERS.items():
            for sl_m, tp_m in EXITS:
                tr = simulate(L0 & m, S0_ & m, sl_m, tp_m)
                if not tr:
                    continue
                ii = np.array([r[0] for r in tr]); pnl = np.array([r[1] for r in tr]) * USD
                pnl_s = pnl - 2 * SLIP * USD; hold = np.array([r[2] for r in tr])
                hr = HOUR[ii]; wk = WEEK[ii]
                for sname, hours in SESSIONS.items():
                    sel = np.isin(hr, list(hours))
                    if sel.sum() < 15:
                        continue
                    r = dict(symbol=SYM, setup=name, params=str(p), filter=fname, sl=sl_m, tp=tp_m, session=sname,
                             trades=int(sel.sum()), med_hold_s=int(np.median(hold[sel])))
                    for w in (0, 1, 2):
                        s2 = sel & (wk == w)
                        r[f"w{w+1}"] = round(float(pnl[s2].sum()), 2); r[f"w{w+1}_slip"] = round(float(pnl_s[s2].sum()), 2)
                        r[f"w{w+1}_n"] = int(s2.sum())
                    out.append(r)
    print(f"  {name} done ({time.time()-t0:.0f}s)", flush=True)

R = pd.DataFrame(out); R.to_csv(f"lab2_{SYM}.csv", index=False)
cand = R[(R.w1_slip > 0) & (R.w2_slip > 0) & (R.w1_n >= 10) & (R.w2_n >= 10)]
print(f"{SYM}: {len(R)} combos; profitable in BOTH week 1 and 2 (after slippage): {len(cand)}; "
      f"of those, week 3 positive: {(cand.w3_slip > 0).sum()} ({(cand.w3_slip > 0).mean()*100 if len(cand) else 0:.0f}%), "
      f"avg week-3 {cand.w3_slip.mean() if len(cand) else 0:+.2f}")

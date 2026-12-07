"""Seconds-scalper lab for BTC (#6): the indicators fast MT5 scalpers use, tested on 14 days of real Exness ticks.

Indicators (all from the PAST only, evaluated every second):
  tick order-flow imbalance (upticks - downticks over the last N ticks), tick speed (ticks in 10 s vs normal),
  micro EMAs (15 s / 60 s / 300 s), 1-minute Bollinger z and RSI, 60-second range breakout, spread vs normal,
  H1 trend/sideways, 1-minute ATR regime, hour of day, Binance real volume + taker buy/sell imbalance.
Setups: momentum burst, micro-pullback in trend, Bollinger fade, range breakout, order-flow reversal.
Fills: buy at ask / sell at bid, exits on the opposite side (real spread every tick), stop checked first.
One trade at a time, 10 s cooldown, 0.01 lot ($0.01 per $1). No time exit (60 min safety cap only in the sim).
Honest check: choose the best settings on week 1 only, then score them on week 2 (never seen).
"""
from __future__ import annotations
import itertools, sys, time
import numpy as np, pandas as pd

t0 = time.time()
SYM = sys.argv[1] if len(sys.argv) > 1 else "BTCUSDm"
USD_PER_POINT = 0.01 if SYM.startswith("BTC") else 1.0     # 0.01 lot: BTC $0.01 per $1, gold $1 per $1
tk = pd.read_csv(f"data/{SYM}_ticks.csv.gz")
tk = tk[tk.ask > tk.bid].reset_index(drop=True)
tk["s"] = (tk.time_msc // 1000).astype(np.int64)
S0, S1 = tk.s.iloc[0], tk.s.iloc[-1]
sec = np.arange(S0, S1 + 1)
g = tk.groupby("s")
f = lambda x: x.reindex(sec)
bid_hi, bid_lo = f(g.bid.max()).ffill().to_numpy(), f(g.bid.min()).ffill().to_numpy()
ask_hi, ask_lo = f(g.ask.max()).ffill().to_numpy(), f(g.ask.min()).ffill().to_numpy()
bid = f(g.bid.last()).ffill().to_numpy(); ask = f(g.ask.last()).ffill().to_numpy()
nt = f(g.size()).fillna(0).to_numpy()
d = np.sign(np.diff(tk.bid.to_numpy(), prepend=tk.bid.iloc[0]))
tk["up"], tk["dn"] = d > 0, d < 0
up = f(tk.groupby("s").up.sum()).fillna(0).to_numpy(); dn = f(tk.groupby("s").dn.sum()).fillna(0).to_numpy()
N = len(sec)
print(f"{len(tk):,} ticks, {N:,} seconds, {N/86400:.1f} days ({time.time()-t0:.0f}s)", flush=True)

ser = lambda a: pd.Series(a)
def roll_sum(a, w): return ser(a).rolling(w, min_periods=1).sum().to_numpy()
spread = ask - bid
F = {}
for w in (10, 30, 60):
    u, dd = roll_sum(up, w), roll_sum(dn, w)
    F[f"imb{w}"] = (u - dd) / np.maximum(u + dd, 1)
F["speed"] = roll_sum(nt, 10) / np.maximum(ser(roll_sum(nt, 10)).rolling(3600, min_periods=60).median().to_numpy(), 1)
px = ser(bid)
for w in (15, 60, 300):
    F[f"ema{w}"] = px.ewm(span=w, adjust=False).mean().to_numpy()
m1 = px.groupby(np.arange(N) // 60)
c1 = m1.last(); h1m = m1.max(); l1m = m1.min()
tr1 = np.maximum(h1m - l1m, (h1m - c1.shift()).abs().combine((l1m - c1.shift()).abs(), max))
atr1 = tr1.rolling(14).mean()
mid = c1.rolling(20).mean(); sd = c1.rolling(20).std()
dl = c1.diff(); rs = dl.clip(lower=0).rolling(14).mean() / (-dl.clip(upper=0)).rolling(14).mean()
rsi1 = 100 - 100 / (1 + rs)
# minute values become known only at the END of the minute -> shift by one minute, then spread to seconds
mi = np.arange(N) // 60
def per_sec(sr): return sr.shift(1).reindex(mi).to_numpy()
F["atr1"] = per_sec(atr1); F["atr_reg"] = per_sec(atr1 / atr1.rolling(240).mean())
F["bbz"] = (bid - per_sec(mid)) / per_sec(sd); F["rsi1"] = per_sec(rsi1)
F["hi60"] = ser(bid_hi).shift(1).rolling(60).max().to_numpy(); F["lo60"] = ser(bid_lo).shift(1).rolling(60).min().to_numpy()
F["spr_ok"] = spread <= ser(spread).rolling(3600, min_periods=60).median().to_numpy() * 1.2
hb = px.groupby(np.arange(N) // 3600).last()
e50, e200 = hb.ewm(span=50, adjust=False).mean(), hb.ewm(span=200, adjust=False).mean()
hidx = np.arange(N) // 3600
tr_h = ((e50 - e200) / (hb.rolling(14).std() + 1e-9)).shift(1)
F["h1"] = tr_h.reindex(hidx).to_numpy()                       # >0 up-trend, <0 down-trend, near 0 sideways
F["hour"] = pd.to_datetime(sec, unit="s").hour.to_numpy()
bn = pd.read_csv("data/binance_BTCUSDT_1m.csv", parse_dates=["time"]).drop_duplicates("time").sort_values("time").reset_index(drop=True)
bn["imb"] = (2 * bn.taker_buy_base - bn.volume) / bn.volume.replace(0, np.nan)
bn["vrel"] = bn.volume / bn.volume.rolling(60).median()
bm = (bn.time.astype("datetime64[s]").astype("int64") // 60).to_numpy()
bmap = pd.DataFrame({"imb": bn.imb.to_numpy(), "vrel": bn.vrel.to_numpy()}, index=bm).shift(1)   # closed minute only
smin = sec // 60
F["bimb"] = bmap.imb.reindex(smin).to_numpy(); F["bvrel"] = bmap.vrel.reindex(smin).to_numpy()
print(f"features ready ({time.time()-t0:.0f}s)", flush=True)


def setup(name, p):
    a = F
    if name == "momentum_burst":           # strong one-sided ticks + fast tape -> go with it
        L = (a[f"imb{p['w']}"] > p["th"]) & (a["speed"] > p["spd"]); S = (a[f"imb{p['w']}"] < -p["th"]) & (a["speed"] > p["spd"])
    elif name == "micro_pullback":         # micro trend up (ema60>ema300), price dips under ema15, ticks turn up
        L = (a["ema60"] > a["ema300"]) & (bid < a["ema15"]) & (a["imb10"] > p["th"])
        S = (a["ema60"] < a["ema300"]) & (bid > a["ema15"]) & (a["imb10"] < -p["th"])
    elif name == "bb_fade":                # stretched beyond the 1-min band + RSI extreme, ticks turning back
        L = (a["bbz"] < -p["z"]) & (a["rsi1"] < 50 - p["r"]) & (a["imb10"] > 0)
        S = (a["bbz"] > p["z"]) & (a["rsi1"] > 50 + p["r"]) & (a["imb10"] < 0)
    elif name == "range_breakout":         # break of the last 60 s range on a fast tape
        L = (bid > a["hi60"]) & (a["speed"] > p["spd"]); S = (bid < a["lo60"]) & (a["speed"] > p["spd"])
    elif name == "flow_reversal":          # heavy Binance volume one way but price ticks the other way (absorption)
        L = (a["bvrel"] > p["v"]) & (a["bimb"] < -0.2) & (a["imb30"] > p["th"])
        S = (a["bvrel"] > p["v"]) & (a["bimb"] > 0.2) & (a["imb30"] < -p["th"])
    return L, S


FILTERS = {
    "none": lambda: np.ones(N, bool),
    "spread": lambda: F["spr_ok"],
    "spread+sideways": lambda: F["spr_ok"] & (np.abs(F["h1"]) < 1.0),
    "spread+with_H1": None,                                  # direction-dependent, handled below
    "spread+busy_hours": lambda: F["spr_ok"] & np.isin(F["hour"], list(range(7, 21))),
    "spread+normal_vol": lambda: F["spr_ok"] & (F["atr_reg"] > 0.7) & (F["atr_reg"] < 1.5),
}
EXITS = [(0.5, 0.5), (0.5, 1.0), (1.0, 1.0), (1.0, 2.0), (2.0, 2.0), (0.3, 1.0)]   # (SL, TP) x 1-min ATR
GRID = {"momentum_burst": [dict(w=w, th=th, spd=s) for w in (10, 30) for th in (0.4, 0.6) for s in (1.5, 2.5)],
        "micro_pullback": [dict(th=th) for th in (0.2, 0.4, 0.6)],
        "bb_fade": [dict(z=z, r=r) for z in (2.0, 2.5, 3.0) for r in (15, 25)],
        "range_breakout": [dict(spd=s) for s in (1.0, 2.0, 3.0)],
        "flow_reversal": [dict(v=v, th=th) for v in (3, 6) for th in (0.2, 0.4)]}


def simulate(L, S, sl_m, tp_m, cap=3600, cool=10):
    ok = np.isfinite(F["atr1"]) & (F["atr1"] > 0)
    sig = np.where(L & ok, 1, np.where(S & ok, -1, 0))
    idx = np.flatnonzero(sig)
    out = []; free = 0
    for i in idx:
        if i < free or i + 2 >= N:
            continue
        dirn = sig[i]; j = i + 1                        # enter on the next second
        e = ask[j] if dirn == 1 else bid[j]; a = F["atr1"][i]
        sl, tp = e - dirn * sl_m * a, e + dirn * tp_m * a
        k1 = min(N, j + cap)
        if dirn == 1:
            hs = np.flatnonzero(bid_lo[j:k1] <= sl); ht = np.flatnonzero(bid_hi[j:k1] >= tp)
        else:
            hs = np.flatnonzero(ask_hi[j:k1] >= sl); ht = np.flatnonzero(ask_lo[j:k1] <= tp)
        a1 = hs[0] if len(hs) else 10**9; b1 = ht[0] if len(ht) else 10**9
        if a1 == b1 == 10**9:
            k = k1 - 1; x = bid[k] if dirn == 1 else ask[k]
        elif a1 <= b1:
            k = j + a1; x = sl
        else:
            k = j + b1; x = tp
        out.append((sec[i], (x - e) * dirn * USD_PER_POINT)); free = k + cool
    return out


def score(tr, a, b):
    p = np.array([x for t, x in tr if a <= t < b])
    if len(p) == 0:
        return 0, 0.0, 0.0, 0.0
    days = pd.Series(p, index=pd.to_datetime([t for t, _ in tr if a <= t < b], unit="s").normalize()).groupby(level=0).sum()
    return len(p), p.sum(), (p > 0).mean() * 100, days.min()


MIDT = S0 + (S1 - S0) // 2
rows = []
for name, plist in GRID.items():
    for p in plist:
        L0, S0_ = setup(name, p)
        for fname, fn in FILTERS.items():
            if fname == "spread+with_H1":
                L, Sx = L0 & F["spr_ok"] & (F["h1"] > 0.5), S0_ & F["spr_ok"] & (F["h1"] < -0.5)
            else:
                m = fn(); L, Sx = L0 & m, S0_ & m
            for sl_m, tp_m in EXITS:
                tr = simulate(L, Sx, sl_m, tp_m)
                n1, p1, w1, wd1 = score(tr, S0, MIDT); n2, p2, w2, wd2 = score(tr, MIDT, S1 + 1)
                rows.append(dict(setup=name, params=str(p), filter=fname, sl=sl_m, tp=tp_m,
                                 wk1_trades=n1, wk1_pnl=round(p1, 2), wk1_win=round(w1), wk1_worst_day=round(wd1, 2),
                                 wk2_trades=n2, wk2_pnl=round(p2, 2), wk2_win=round(w2), wk2_worst_day=round(wd2, 2)))
    print(f"{name} done ({time.time()-t0:.0f}s)", flush=True)

R = pd.DataFrame(rows); R.to_csv(f"seconds_lab_{SYM}.csv", index=False)
pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 40)
print(f"\n{len(R)} combinations tested. Week-1 profitable: {(R.wk1_pnl > 0).sum()}, both weeks profitable: {((R.wk1_pnl > 0) & (R.wk2_pnl > 0)).sum()}")
act = R[R.wk1_trades >= 30]
print("\nTOP 15 chosen on WEEK 1 (>=30 trades) and how they did on unseen WEEK 2:")
print(act.sort_values("wk1_pnl", ascending=False).head(15).to_string(index=False))
print("\nBest per setup (by week 1) -> week 2:")
print(act.loc[act.groupby("setup").wk1_pnl.idxmax()].to_string(index=False))
top = act.sort_values("wk1_pnl", ascending=False).head(20)
print(f"\nTop-20 by week 1: avg week-1 {top.wk1_pnl.mean():+.2f}, avg week-2 {top.wk2_pnl.mean():+.2f}, week-2 positive {(top.wk2_pnl > 0).sum()}/20")

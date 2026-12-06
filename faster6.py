"""Bot #6 (range bounce) - faster settings? Tick-exact on 14 days of BTCUSDm ticks, real spread, 0.01 lot,
same exits as live (stop 2xATR, target 2R, stop to entry+$2 at +0.5R, 30-min time stop), heavy-flow filter on,
max 3 open. Varies candle length, band width and RSI limits. Tune first 9 days / test last 5."""
import itertools, os, sys
sys.path.insert(0, os.getcwd())
sys.path.insert(0, r"C:\Users\User\AppData\Local\Temp\claude\s\358465406632\scratchpad")
import numpy as np
import pandas as pd
from momentum_scale import T, BID, ASK, SPLIT, bars
from settings import load_config
from strategy import compute_signals
from backtest import resample

bn = pd.read_csv("data/binance_BTCUSDT_1m.csv", parse_dates=["time"])
bn["mult"] = bn.volume / bn.volume.rolling(60).median().shift(1)
bn["imb"] = (2 * bn.taker_buy_base - bn.volume) / bn.volume
bn["avail"] = bn.time.map(lambda x: int(x.timestamp())) + 63
SELLS = bn[(bn.mult >= 8) & (bn.imb <= -0.3)].avail.to_numpy()
BUYS = bn[(bn.mult >= 8) & (bn.imb >= 0.3)].avail.to_numpy()
cfg = load_config("config_btc_seconds.toml")
BARS = {s: bars(s) for s in (30, 60)}


def blocked(t, d):
    arr = SELLS if d == 1 else BUYS
    j = np.searchsorted(arr, t, side="right")
    return j > 0 and t - arr[j - 1] <= 300


def entries(sec, bb, rb, rs):
    b = BARS[sec]
    p = dict(cfg["strategy"], bb_std=bb, rsi_buy_below=rb, rsi_sell_above=rs)
    s = compute_signals(b, resample(b, 300), p, sec, 300)
    s = s[s.signal != 0]
    return [(int(t.timestamp()) + sec, int(d), a) for t, d, a in zip(s.time, s.signal, s.atr)
            if not blocked(int(t.timestamp()) + sec, int(d))]


def one_trade(t0, d, a, max_hold=1800):
    i = np.searchsorted(T, t0)
    if i >= len(T) - 1: return None
    px = ASK[i] if d == 1 else BID[i]
    R = 2.0 * a
    j = min(np.searchsorted(T, t0 + max_hold), len(T))
    mv = ((BID if d == 1 else ASK)[i:j] - px) * d
    if not len(mv): return None
    best = np.maximum.accumulate(mv)
    sl = np.where(best >= 0.5 * R, 2.0, -R)
    hs = np.nonzero(mv <= sl)[0]; ht = np.nonzero(mv >= 2 * R)[0]
    a1 = ht[0] if len(ht) else 10**12; z = hs[0] if len(hs) else 10**12
    if a1 == z == 10**12: k, out = len(mv) - 1, mv[-1]
    elif a1 < z: k, out = a1, 2 * R
    else: k, out = z, sl[z]
    return out * 0.01, T[min(i + k, len(T) - 1)]


def run(ent, max_open=3):
    open_until, res = [], []
    for t0, d, a in ent:
        open_until = [x for x in open_until if x > t0]
        if len(open_until) >= max_open: continue
        r = one_trade(t0, d, a)
        if r is None: continue
        res.append((t0, r[0])); open_until.append(r[1])
    return res


rows = []
for sec, bb, (rb, rs) in itertools.product((60, 30), (2.0, 1.75, 1.5), ((40, 60), (45, 55), (50, 50))):
    r = run(entries(sec, bb, rb, rs))
    row = dict(candle_s=sec, bb_std=bb, rsi=f"{rb}/{rs}")
    for part, sel, dd in (("tune", lambda t: t < SPLIT, 9), ("test", lambda t: t >= SPLIT, (T[-1] - SPLIT) / 86400)):
        pn = np.array([x[1] for x in r if sel(x[0])])
        row[f"{part}_$day"] = round(pn.sum() / dd, 2); row[f"{part}_tr_day"] = round(len(pn) / dd, 1)
        row[f"{part}_win%"] = round((pn > 0).mean() * 100) if len(pn) else 0
        daily = pd.Series(pn, index=pd.to_datetime([x[0] for x in r if sel(x[0])], unit="s")).resample("D").sum()
        row[f"{part}_worst"] = round(daily.min(), 1) if len(daily) else 0
    rows.append(row)
    print(row, flush=True)
df = pd.DataFrame(rows)
df.to_csv("tune_faster6.csv", index=False)
print()
print(df.to_string(index=False))

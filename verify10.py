import sys; sys.argv = ["x", "XAUUSDm"]
exec(open("seconds_lab.py", encoding="utf-8").read().split("MIDT = S0")[0])
import micro_scalp as ms
L0, S0_ = setup("micro_pullback", dict(th=0.2)); m = F["spr_ok"] & (F["atr_reg"] > 0.7) & (F["atr_reg"] < 1.5)
lab = np.where(L0 & m, 1, np.where(S0_ & m, -1, 0))
tm = tk.time_msc.to_numpy()
m1 = px.groupby(np.arange(N) // 60).agg(["max", "min", "last"]).rename(columns={"max": "high", "min": "low", "last": "close"})
rng = np.random.default_rng(1)
cand = np.flatnonzero(lab != 0); cand = cand[cand > 20000]
pick = np.concatenate([rng.choice(cand, 300, replace=False), rng.choice(np.arange(20000, N - 1), 700, replace=False)])
agree = tot = 0; bad = []
for i in pick:
    s_end = sec[i]
    a, b = np.searchsorted(tm, (s_end - 3600) * 1000), np.searchsorted(tm, (s_end + 1) * 1000)
    w = tk.iloc[a:b][["time_msc", "bid", "ask"]]
    if len(w) < 100: continue
    mi_ = i // 60
    atr, reg = ms.atr_minutes(m1.iloc[max(0, mi_ - 300):mi_])
    d, why = ms.signal(ms.per_second(w), atr, reg, {})
    tot += 1; agree += d == lab[i]
    if d != lab[i] and len(bad) < 5: bad.append((i, lab[i], d, why))
print(f"live signal == test signal on {agree}/{tot} sampled seconds ({agree/tot*100:.1f}%)"); print(bad)

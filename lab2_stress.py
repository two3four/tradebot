import sys
SYM, SETUP, P, H0, H1, SL, TP = sys.argv[1], sys.argv[2], eval(sys.argv[3]), int(sys.argv[4]), int(sys.argv[5]), float(sys.argv[6]), float(sys.argv[7])
FILT = sys.argv[8] if len(sys.argv) > 8 else "none"
sys.argv = ["x", SYM]
exec(open("seconds_lab2.py", encoding="utf-8").read().split("out = []")[0])
L0, S0_ = setup(SETUP, P); hrs = (HOUR >= H0) & (HOUR < H1); m = FILTERS[FILT] & hrs
tr = simulate(L0 & m, S0_ & m, SL, TP)
ii = np.array([r[0] for r in tr]); raw = np.array([r[1] for r in tr]); hold = np.array([r[2] for r in tr])
days = DAY[ii]
print(f"\n{SYM} {SETUP} {P} {FILT} SL {SL} TP {TP} x 1-min ATR, hours {H0:02d}-{H1:02d} UTC: {len(tr)} trades, "
      f"median hold {np.median(hold)/60:.1f} min, win {np.mean(raw>0)*100:.0f}%, median spread {MED_SPREAD:g}")
for slip_mult in (0, 0.25, 0.5, 1.0):
    pnl = (raw - 2 * slip_mult * MED_SPREAD) * USD
    d = pd.Series(pnl).groupby(days).sum(); d = d[d.index.dayofweek < 5]
    wk = pd.Series(pnl).groupby(WEEK[ii]).sum().round(1).tolist()
    print(f"  slippage {slip_mult:.2f} x spread per side: total {pnl.sum():+.1f}, weeks {wk}, per trading day {d.mean():+.2f}, "
          f"up days {(d>0).sum()}/{len(d)}, worst day {d.min():+.1f}, per trade {pnl.mean():+.3f}")
risk = SL * np.nanmedian(F["atr1"][ii]) * USD
print(f"  typical loss at stop (0.01 lot): ${risk:.2f}; min lot {info.volume_min}")

"""Download ~3 weeks of real Exness ticks per symbol (day by day) into data/<SYM>_ticks3w.csv.gz."""
import MetaTrader5 as mt5, pandas as pd, time, sys, os
from datetime import datetime, timezone, timedelta
SYMS = sys.argv[1:] or ["EURUSDm", "GBPUSDm", "USDJPYm", "AUDUSDm", "USDCADm", "EURJPYm", "GBPJPYm", "XAGUSDm",
                        "USOILm", "ETHUSDm", "US30m", "USTECm", "US500m", "DE30m", "XAUUSDm", "BTCUSDm"]
mt5.initialize()
for sym in SYMS:
    out = f"data/{sym}_ticks3w.csv.gz"
    if os.path.exists(out): print(sym, "exists"); continue
    mt5.symbol_select(sym, True); parts = []; t0 = time.time()
    d = datetime(2026, 11, 16, tzinfo=timezone.utc)
    while d < datetime(2026, 12, 7, tzinfo=timezone.utc):
        t = mt5.copy_ticks_range(sym, d, d + timedelta(days=1), mt5.COPY_TICKS_ALL)
        if t is not None and len(t): parts.append(pd.DataFrame(t)[["time_msc", "bid", "ask"]])
        d += timedelta(days=1)
    if parts:
        df = pd.concat(parts).drop_duplicates("time_msc"); df.to_csv(out, index=False, compression="gzip")
        print(sym, len(df), "ticks", f"{time.time()-t0:.0f}s", flush=True)
    else:
        print(sym, "NO TICKS", mt5.last_error(), flush=True)

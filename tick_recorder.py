"""Daily gold tick recorder - builds a tick history longer than the ~3 weeks Exness keeps.

Saves one file per finished UTC day: data/ticks_daily/<SYMBOL>/YYYY-MM-DD.csv.gz  (time_msc, bid, ask)
then rebuilds data/<SYMBOL>_ticksall.csv.gz (all days joined) for the test scripts.

SAFETY
- Only ever talks to the TEST MT5 copy (C:/MT5_test, portable, demo account). Never the main/live MT5:
  big history requests freeze a terminal for minutes, and the live bots run on the main one.
- Fetches 1 hour at a time and only days from the last RECENT_DAYS, so each call is short.
- Stops at the first failed call instead of retrying (a failed call can block the terminal ~2 min).

Usage:  python tick_recorder.py            (run daily by Windows Task Scheduler, "GoldTickRecorder")
        python tick_recorder.py --seed     (one time: split the existing 3-week file into daily files)
"""
import os, sys, time, glob, logging
from datetime import datetime, timezone, timedelta
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
TEST_TERMINAL = "C:/MT5_test/terminal64.exe"
SYMBOL = "XAUUSDm"            # gold on the Exness demo
RECENT_DAYS = 14              # never ask for days older than this (Exness drops ticks after ~3 weeks)
OUT_DIR = os.path.join(HERE, "data", "ticks_daily", SYMBOL)
ALL_FILE = os.path.join(HERE, "data", f"{SYMBOL}_ticksall.csv.gz")
COLS = ["time_msc", "bid", "ask"]

os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(os.path.join(HERE, "logs"), exist_ok=True)
logging.basicConfig(filename=os.path.join(HERE, "logs", "tick_recorder.log"), level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("rec")


def day_file(d):
    return os.path.join(OUT_DIR, d.strftime("%Y-%m-%d") + ".csv.gz")


def seed():
    """Split the 3-week file already downloaded into daily files (no MT5 calls)."""
    src = os.path.join(HERE, "data", f"{SYMBOL}_ticks3w.csv.gz")
    df = pd.read_csv(src)
    day = pd.to_datetime(df["time_msc"], unit="ms", utc=True).dt.strftime("%Y-%m-%d")
    for d, part in df.groupby(day):
        f = os.path.join(OUT_DIR, d + ".csv.gz")
        if not os.path.exists(f):
            part[COLS].to_csv(f, index=False, compression="gzip")
            log.info("seeded %s: %d ticks", d, len(part))
    print("seeded", day.nunique(), "days")


def record():
    import MetaTrader5 as mt5
    if not mt5.initialize(TEST_TERMINAL, portable=True, timeout=60000):
        log.error("cannot connect to the test MT5: %s", mt5.last_error()); return 1
    try:
        acc = mt5.account_info()
        if acc is None or acc.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO:
            log.error("test MT5 is not on a demo account - refusing to run"); return 1
        mt5.symbol_select(SYMBOL, True)
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        saved = 0
        for back in range(RECENT_DAYS, 0, -1):          # oldest first, only finished days
            d = today - timedelta(days=back)
            if d.weekday() == 5 or os.path.exists(day_file(d)):   # Saturday: gold closed
                continue
            parts, t0 = [], time.time()
            for h in range(24):
                a = d + timedelta(hours=h)
                t = mt5.copy_ticks_range(SYMBOL, a, a + timedelta(hours=1), mt5.COPY_TICKS_ALL)
                if t is None:
                    log.error("%s %02d:00 call failed (%s) - stopping for today", d.date(), h, mt5.last_error())
                    return 1
                if len(t):
                    parts.append(pd.DataFrame(t)[COLS])
            if not parts:
                log.info("%s: no ticks (market closed)", d.date()); continue
            df = pd.concat(parts).drop_duplicates("time_msc").sort_values("time_msc")
            df.to_csv(day_file(d), index=False, compression="gzip")
            saved += 1
            log.info("%s: %d ticks saved in %.0fs", d.date(), len(df), time.time() - t0)
        log.info("done: %d new day(s)", saved)
        return 0
    finally:
        mt5.shutdown()


def rebuild_all():
    files = sorted(glob.glob(os.path.join(OUT_DIR, "*.csv.gz")))
    if not files:
        return
    df = pd.concat(pd.read_csv(f) for f in files).drop_duplicates("time_msc").sort_values("time_msc")
    df.to_csv(ALL_FILE, index=False, compression="gzip")
    first, last = os.path.basename(files[0])[:10], os.path.basename(files[-1])[:10]
    log.info("all-days file: %d days, %s to %s, %d ticks", len(files), first, last, len(df))
    print(f"{len(files)} days saved ({first} to {last}), {len(df):,} ticks")


if __name__ == "__main__":
    if "--seed" in sys.argv:
        seed(); rc = 0
    else:
        rc = record()
    rebuild_all()
    sys.exit(rc)

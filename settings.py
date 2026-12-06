"""Config loading and small shared helpers (no MT5 dependency)."""
from __future__ import annotations

import tomllib
from datetime import datetime, time as dtime
from pathlib import Path

TF_SECONDS = {"M1": 60, "M2": 120, "M3": 180, "M5": 300, "M10": 600, "M15": 900,
              "M30": 1800, "H1": 3600, "H4": 14400}


def load_config(path: str | Path = "config.toml") -> dict:
    with open(path, encoding="utf-8-sig") as f:   # tolerate BOM from Windows editors
        cfg = tomllib.loads(f.read())
    for tf_key in ("entry_timeframe", "trend_timeframe"):
        tf = cfg["symbol"][tf_key]
        if tf not in TF_SECONDS:
            raise ValueError(f"Unsupported timeframe {tf!r}; use one of {list(TF_SECONDS)}")
    return cfg


def _parse_hhmm(s: str) -> dtime:
    h, m = s.split(":")
    return dtime(int(h), int(m))


def in_session(ts: datetime, session: dict) -> bool:
    """True if `ts` (broker server time) is inside the trading window and not past Friday cutoff."""
    t = ts.time()
    start, end = _parse_hhmm(session["trade_start"]), _parse_hhmm(session["trade_end"])
    inside = start <= t < end if start <= end else (t >= start or t < end)  # supports overnight
    if not inside:
        return False
    if session.get("weekends", False):          # 24/7 markets such as BTC
        return True
    cutoff = session.get("friday_cutoff", "")
    if cutoff and ts.weekday() == 4 and t >= _parse_hhmm(cutoff):
        return False
    return ts.weekday() < 5


def session_ended(ts: datetime, session: dict) -> bool:
    return not in_session(ts, session)

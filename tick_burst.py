"""Bot #12 - activity-pump scalper (tick burst), same rule as the tick test reason_test.py ("burst3 with").

Every second, from the last ~11 minutes of live ticks:
  rate10    = ticks in the last 10 seconds
  rate_norm = ticks in the last 600 seconds / 60   (the normal number of ticks per 10 seconds)
  move10    = mid price now - mid price 10 seconds ago
Signal when rate10 >= burst_mult x rate_norm AND |move10| >= burst_move: trade WITH the move.
Stop `burst_sl` $, target `burst_tp` $ (test: 3 / 6). Test on 21 days of ticks: ~20 trades/day, 36% win,
+$4.86/day at 0.01 lot, +54 train / +48 unseen. Small edge - demo first.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def per_second(ticks: pd.DataFrame) -> pd.DataFrame:
    """Per-second last mid and tick count (every tick row counts, like the recorded data)."""
    t = ticks[ticks.ask > ticks.bid]
    s = (t.time_msc // 1000).astype(np.int64)
    g = pd.DataFrame({"s": s, "mid": (t.bid + t.ask) / 2}).groupby("s")
    idx = np.arange(s.iloc[0], s.iloc[-1] + 1)
    out = pd.DataFrame({"mid": g.mid.last(), "n": g.mid.size()}).reindex(idx)
    out["mid"] = out["mid"].ffill()
    out["n"] = out["n"].fillna(0)
    return out


def signal(sec: pd.DataFrame, now_s: int, p: dict) -> tuple[int, str]:
    """Direction (1 buy, -1 sell, 0 none) and a reason, decided on the last complete second before now_s."""
    sec = sec[sec.index < now_s]
    if len(sec) < 620:
        return 0, "collecting ticks (needs 10 minutes)"
    mult, mv_min = float(p.get("burst_mult", 3.0)), float(p.get("burst_move", 0.3))
    rate10 = sec.n.iloc[-10:].sum()
    rate_norm = sec.n.iloc[-600:].sum() / 60
    move = sec.mid.iloc[-1] - sec.mid.iloc[-11]
    if sec.n.iloc[-60:].sum() == 0:
        return 0, "market quiet (no ticks for a minute)"
    if rate_norm <= 0 or rate10 < mult * rate_norm:
        return 0, f"activity {rate10:.0f} ticks/10s = {rate10 / max(rate_norm, 1e-9):.1f}x normal (needs {mult:.0f}x)"
    if abs(move) < mv_min:
        return 0, f"activity pump {rate10 / rate_norm:.1f}x but price moved only {move:+.2f} (needs {mv_min:.2f})"
    d = 1 if move > 0 else -1
    return d, f"activity pump {rate10 / rate_norm:.1f}x normal, price {move:+.2f} in 10 s -> {'BUY' if d == 1 else 'SELL'} with it"

"""Pre-trade circuit breakers for the live bots (all optional, configured per bot).

Each check returns a reason string when a NEW entry must be refused, else None. Open trades are never
touched by these checks; only `friday_flatten_due` closes positions (weekend-gap protection for gold).

[session]
no_entry_windows = ["20:55-22:05"]   # broker-time windows with no new entries (daily rollover spread spike)
flatten_friday_at = "20:45"          # close this bot's positions on Friday at/after this time; no entries in
                                     # the hour before it (gold closes ~21:00 UTC Friday, reopens Sunday ~23:00)
[risk]
account_daily_loss_pct = 20          # ALL bots stop opening trades if the whole account is down this much today
stale_feed_seconds = 30              # refuse entries when the last tick is older than this (frozen feed)
news_move_atr = 3.0                  # refuse entries for news_pause_minutes after a 60-second move > this x ATR
news_pause_minutes = 10
max_slippage_points = 300            # a fill worse than this counts as a bad fill ...
max_bad_fills_per_day = 3            # ... and after this many the bot stops opening trades for the day
max_order_latency_ms = 3000          # log a warning when an order round-trip is slower than this
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta

import MetaTrader5 as mt5

log = logging.getLogger("guards")
_news_until: dict[str, float] = {}


def _hhmm(s: str) -> int:
    return int(s[:2]) * 60 + int(s[3:5])


def rollover_window(now: datetime, sess: dict) -> str | None:
    m = now.hour * 60 + now.minute
    for w in sess.get("no_entry_windows", []) or []:
        a, b = _hhmm(w[:5]), _hhmm(w[6:11])
        if (a <= m < b) if a <= b else (m >= a or m < b):
            return f"no-entry window {w} (rollover spreads)"
    return None


def friday_flatten_due(now: datetime, sess: dict, lead_minutes: int = 0) -> bool:
    f = sess.get("flatten_friday_at", "")
    return bool(f) and now.weekday() == 4 and now.hour * 60 + now.minute >= _hhmm(f) - lead_minutes


def pre_weekend(now: datetime, sess: dict) -> str | None:
    if friday_flatten_due(now, sess, lead_minutes=60):
        return f"weekend protection - no new trades within 1 h of the Friday {sess['flatten_friday_at']} flatten"
    return None


def stale_feed(symbol: str, r: dict) -> str | None:
    """Refuse entries if no new tick has arrived for stale_feed_seconds (measured on the local clock)."""
    lim = r.get("stale_feed_seconds", 0)
    if not lim:
        return None
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return "no price feed"
    seen = _last_change.get(symbol)
    if seen is None or seen[0] != tick.time_msc:
        _last_change[symbol] = (tick.time_msc, time.time())
        return None
    age = time.time() - seen[1]
    return f"price feed stale ({age:.0f}s without a new tick)" if age > lim else None


_last_change: dict[str, tuple[int, float]] = {}


def news_spike(symbol: str, atr_value: float | None, r: dict) -> str | None:
    k = r.get("news_move_atr", 0)
    if not k or not atr_value:
        return None
    now = time.time()
    if _news_until.get(symbol, 0) > now:
        return f"news-spike pause ({(_news_until[symbol] - now) / 60:.0f} min left)"
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return None
    ticks = mt5.copy_ticks_from(symbol, int(tick.time) - 60, 100000, mt5.COPY_TICKS_INFO)
    if ticks is None or len(ticks) < 2:
        return None
    move = float(ticks["bid"].max() - ticks["bid"].min())
    if move > k * atr_value:
        _news_until[symbol] = now + r.get("news_pause_minutes", 10) * 60
        log.warning("%s moved %.2f in 60 s (> %.1f x ATR %.2f) - pausing new entries %d min",
                    symbol, move, k, atr_value, r.get("news_pause_minutes", 10))
        return f"news spike: {move:.2f} move in 60 s"
    return None


def account_kill_switch(r: dict, server_midnight_epoch: float) -> str | None:
    """Whole-account daily loss (all bots + manual trades, closed + floating) vs the day's starting balance."""
    pct = r.get("account_daily_loss_pct", 0)
    if not pct:
        return None
    acc = mt5.account_info()
    if acc is None:
        return "no account info"
    now = datetime.now()
    deals = mt5.history_deals_get(now - timedelta(days=3), now + timedelta(days=2)) or []
    closed = sum(d.profit + d.commission + d.swap + d.fee for d in deals
                 if d.time >= server_midnight_epoch and d.entry in (1, 3))      # 1 = out, 3 = out_by
    day_start = acc.balance - closed
    day_pnl = acc.equity - day_start
    if day_start > 0 and day_pnl <= -day_start * pct / 100:
        return f"ACCOUNT kill switch: whole account {day_pnl:.2f} today (limit -{pct}% of {day_start:.2f})"
    return None


def losses_today(magic: int, server_midnight_epoch: float, r: dict) -> str | None:
    """Stop this bot for the day after max_losses_per_day losing trades (tested: worst days about halved for
    #7 and #8 with 3, profit about unchanged, in both halves of the data)."""
    n = r.get("max_losses_per_day", 0)
    if not n:
        return None
    now = datetime.now()
    deals = mt5.history_deals_get(now - timedelta(days=3), now + timedelta(days=2)) or []
    lost = sum(1 for d in deals if d.magic == magic and d.time >= server_midnight_epoch and d.entry in (1, 3)
               and d.profit + d.commission + d.swap + d.fee < 0)
    return f"{lost} losing trades today (limit {n}) - done for today" if lost >= n else None


class FillMonitor:
    """Counts bad fills (slippage beyond max_slippage_points) per day and times order round-trips."""

    def __init__(self, r: dict, point: float):
        self.r, self.point, self.day, self.bad = r, point, None, 0

    def blocked(self, today) -> str | None:
        if self.day != today:
            self.day, self.bad = today, 0
        lim = self.r.get("max_bad_fills_per_day", 0)
        if lim and self.bad >= lim:
            return f"{self.bad} bad fills today - entries halted until tomorrow"
        return None

    def record(self, today, requested: float, filled: float, direction: int, latency_ms: float) -> None:
        if self.day != today:
            self.day, self.bad = today, 0
        slip_pts = (filled - requested) * direction / self.point if filled else 0.0
        if latency_ms > self.r.get("max_order_latency_ms", 3000):
            log.warning("Slow order: %.0f ms round-trip", latency_ms)
        if slip_pts > self.r.get("max_slippage_points", 10**9):
            self.bad += 1
            log.warning("Bad fill: slipped %.0f points (limit %s) - %d today", slip_pts,
                        self.r.get("max_slippage_points"), self.bad)

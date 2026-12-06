"""Heavy order-flow check from Binance's public BTCUSDT 1-minute data (real exchange volume, aggressor side).

Exness BTC is a CFD with no real volume or order book, so the bot reads Binance's free public market data
(no account, no key, nothing about you is sent). A "heavy" minute has volume >= vol_mult x the median of the
previous 60 minutes and an aggressor imbalance (taker buys - taker sells) / volume of at least `imbalance`.
Tested on 14 days of ticks: skipping range-bot BUYs for 5 min after heavy SELLING (and SELLs after heavy BUYING)
improved results in both the tuning and the test period.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.request

log = logging.getLogger("flow")
HOSTS = ("https://data-api.binance.vision", "https://api.binance.com")
_cache: dict = {"t": 0.0, "bars": None}


def recent_bars(limit: int = 70) -> list | None:
    """Closed Binance BTCUSDT 1-minute bars (cached 20 s). None if Binance can't be reached."""
    if _cache["bars"] is not None and time.time() - _cache["t"] < 20:
        return _cache["bars"]
    for host in HOSTS:
        try:
            url = f"{host}/api/v3/klines?symbol=BTCUSDT&interval=1m&limit={limit}"
            k = json.loads(urllib.request.urlopen(url, timeout=5).read())
            now_ms = time.time() * 1000
            bars = [(int(r[0]) // 1000, float(r[5]), float(r[9])) for r in k if r[6] < now_ms]  # closed only
            _cache.update(t=time.time(), bars=bars)
            return bars
        except Exception as e:   # try the next host
            log.debug("Binance %s failed: %s", host, e)
    return None


def blocked(direction: int, vol_mult: float = 8, imbalance: float = 0.3, minutes: int = 5) -> str | None:
    """Reason string if a trade in `direction` should be skipped because of heavy opposite flow, else None."""
    bars = recent_bars()
    if not bars or len(bars) < 62:
        log.warning("Binance order-flow data unavailable - trading without the flow filter")
        return None
    vols = [v for _, v, _ in bars]
    now = time.time()
    for i in range(61, len(bars)):
        t_open, vol, taker_buy = bars[i]
        if now - (t_open + 60) > minutes * 60:
            continue
        prev = sorted(vols[i - 60:i])
        med = (prev[29] + prev[30]) / 2
        if med <= 0 or vol < vol_mult * med:
            continue
        imb = (2 * taker_buy - vol) / vol
        if direction == 1 and imb <= -imbalance:
            return f"heavy SELLING on Binance {int((now - t_open - 60) // 60)} min ago ({vol / med:.0f}x volume)"
        if direction == -1 and imb >= imbalance:
            return f"heavy BUYING on Binance {int((now - t_open - 60) // 60)} min ago ({vol / med:.0f}x volume)"
    return None

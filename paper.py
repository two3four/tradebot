"""Paper trading: virtual balance and positions on live MT5 prices (used in --dry-run).

Trades open at the live ask (buy) / bid (sell), so the real spread is paid, and close at the live
tick that crosses the stop, target or time stop. Profit is calculated by MT5 itself
(order_calc_profit), so it is in the account currency (USC on a cent account).
State is saved to a JSON file so it survives restarts.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import MetaTrader5 as mt5


class PaperBook:
    def __init__(self, path: str | Path, symbol: str, start_balance: float):
        self.path, self.sym = Path(path), symbol
        if self.path.exists():
            self.s = json.loads(self.path.read_text(encoding="utf-8"))
        else:
            self.s = {"start_balance": start_balance, "balance": start_balance,
                      "positions": [], "closed": [], "next_id": 1}
            self.save()

    # ------------------------------------------------------------------ state
    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.s), encoding="utf-8")
        for i in range(20):   # retry if Windows briefly locks the file (antivirus, backup, a reader)
            try:
                os.replace(tmp, self.path)
                return
            except PermissionError:
                time.sleep(0.05)
        os.replace(tmp, self.path)   # last try: let a persistent problem surface in the log

    @property
    def balance(self) -> float:
        return self.s["balance"]

    @property
    def positions(self) -> list[dict]:
        return self.s["positions"]

    def profit(self, pos: dict, price: float) -> float:
        otype = mt5.ORDER_TYPE_BUY if pos["dir"] == 1 else mt5.ORDER_TYPE_SELL
        p = mt5.order_calc_profit(otype, self.sym, pos["lots"], pos["open"], price)
        return float(p) if p is not None else 0.0

    def floating(self) -> float:
        tick = mt5.symbol_info_tick(self.sym)
        if not tick:
            return 0.0
        return sum(self.profit(p, tick.bid if p["dir"] == 1 else tick.ask) for p in self.positions)

    # ------------------------------------------------------------------ trading
    def open(self, direction: int, lots: float, price: float, sl: float, tp: float,
             t_epoch: float, R: float) -> dict:
        pos = {"id": self.s["next_id"], "dir": direction, "lots": lots, "open": price, "sl": sl,
               "tp": tp, "R": R, "open_time": t_epoch, "be": False}
        self.s["next_id"] += 1
        self.positions.append(pos)
        self.save()
        return pos

    def close(self, pos: dict, price: float, t_epoch: float, reason: str) -> float:
        pnl = self.profit(pos, price)
        self.s["balance"] += pnl
        self.positions.remove(pos)
        self.s["closed"].append({**pos, "close": price, "close_time": t_epoch, "reason": reason, "pnl": pnl})
        self.s["closed"] = self.s["closed"][-500:]
        self.save()
        return pnl

    def today(self, midnight_epoch: float) -> tuple[float, int, float | None]:
        """(closed P/L today, entries today, last entry time) - all in server time."""
        pnl = sum(c["pnl"] for c in self.s["closed"] if c["close_time"] >= midnight_epoch)
        opens = [p["open_time"] for p in self.s["closed"] + self.positions if p["open_time"] >= midnight_epoch]
        return pnl, len(opens), max(opens) if opens else None

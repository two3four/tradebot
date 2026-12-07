"""Profit lock + re-entry at the same price (user's idea, bot #7).

1. LOCK: when an open trade is up `lock_move + lock_trigger_extra` (gold $, e.g. 1.00 + 0.60), its stop moves to
   entry + lock_move (+ small buffer). The stop is hit on the other side of the spread, so the close nets about
   +lock_move per 1.00 lot after the spread.
2. RE-ENTER: if that locked stop closes the trade, the bot waits. When the price comes back to the ORIGINAL entry
   price (before touching the original target or stop), it opens the same trade again (same lots, same stop, same
   target). That trade can lock and re-enter again, up to `max_reentries` times per setup.
   The setup ends when the price touches the original target or stop, after `reentry_hours`, or at the Friday flatten.

Tested on 3 months of M1 gold (lock +$1, up to 10 re-entries): about $2.23/day vs $4.58/day without the lock,
worst day -$32 vs -$44 (1.00 lot). Market orders on touch (no pending orders left behind if the bot stops).
State is kept in a JSON file so a restart keeps the setups.
"""
import json, logging, os, time
import MetaTrader5 as mt5
import mt5_client as mc
import guards

log = logging.getLogger("lock")


class LockReentry:
    def __init__(self, sym: str, magic: int, r: dict, sess: dict, state_file: str, rr: float):
        self.sym, self.magic, self.r, self.sess, self.file, self.rr = sym, magic, r, sess, state_file, rr
        self.lock = float(r.get("lock_move", 0) or 0)
        self.extra = float(r.get("lock_trigger_extra", 0.6))
        self.buffer = float(r.get("lock_buffer", 0.10))
        self.max_re = int(r.get("max_reentries", 10))
        self.hours = float(r.get("reentry_hours", 24))
        self.enabled = self.lock > 0
        self.s = {"setups": {}}
        if os.path.exists(self.file):
            try:
                self.s = json.load(open(self.file))
            except Exception:
                log.exception("could not read %s - starting empty", self.file)

    def _save(self):
        tmp = self.file + ".tmp"
        json.dump(self.s, open(tmp, "w"), indent=1)
        os.replace(tmp, self.file)

    def waiting(self) -> bool:
        """True while a setup is waiting to re-enter - no NEW signal trades then (one setup at a time)."""
        return any(v["status"] == "waiting" for v in self.s["setups"].values())

    def n_waiting(self) -> int:
        """Setups waiting to re-enter. Each one holds a trade slot (max_open_positions), as in the 2-trade test."""
        return sum(v["status"] == "waiting" for v in self.s["setups"].values())

    def describe(self) -> str:
        w = [v for v in self.s["setups"].values() if v["status"] == "waiting"]
        if not w:
            return ""
        return " | ".join(self._desc(v) for v in w)

    def _desc(self, v) -> str:
        return (f"locked +{self.lock:.2f} - waiting to {'BUY' if v['dir'] == 1 else 'SELL'} again at {v['entry']:.2f} "
                f"(re-entry {v['count'] + 1}/{self.max_re}; ends at {v['tp']:.2f} or {v['sl']:.2f})")

    # ------------------------------------------------------------------ called every loop from Bot.manage
    def step(self, positions, info, tick, now, gate) -> None:
        if not self.enabled or tick is None:
            return
        S = self.s["setups"]
        changed = False
        open_tickets = {p.ticket for p in positions}
        # adopt trades this module has not seen yet (new signal trades, or the open trade at first start)
        for p in positions:
            if not any(v.get("ticket") == p.ticket for v in S.values()):
                d = 1 if p.type == mt5.POSITION_TYPE_BUY else -1
                locked = bool(p.sl) and (p.sl - p.price_open) * d > 0     # stop already in profit (e.g. after a restart)
                sl0 = p.price_open - d * abs(p.tp - p.price_open) / self.rr if locked else p.sl   # original stop
                S[str(p.ticket)] = {"dir": d, "entry": p.price_open, "sl": round(sl0, info.digits), "tp": p.tp,
                                    "lots": p.volume, "count": 0, "ticket": p.ticket, "status": "in_trade",
                                    "locked": locked, "created": time.time()}
                log.info("tracking ticket %s for lock/re-entry (entry %.2f SL %.2f TP %.2f)", p.ticket,
                         p.price_open, p.sl, p.tp)
                changed = True
        # 1. lock profit on open trades
        min_gap = (info.trade_stops_level + 1) * info.point
        for p in positions:
            d = 1 if p.type == mt5.POSITION_TYPE_BUY else -1
            cur = tick.bid if d == 1 else tick.ask
            gain = (cur - p.price_open) * d
            lock_sl = round(p.price_open + d * (self.lock + self.buffer), info.digits)
            if gain >= self.lock + self.extra and (p.sl - lock_sl) * d < 0 and (cur - lock_sl) * d >= min_gap:
                res = mc.modify_sl(p, lock_sl)
                ok = res is not None and res.retcode == mt5.TRADE_RETCODE_DONE
                log.info("Ticket %s up %.2f: stop %.2f -> %.2f to lock +%.2f (%s)", p.ticket, gain, p.sl, lock_sl,
                         self.lock, "ok" if ok else getattr(res, "comment", mt5.last_error()))
                if ok:
                    for v in S.values():
                        if v.get("ticket") == p.ticket:
                            v["locked"] = True
                    changed = True
        # 2. trades that closed: locked-stop close -> wait to re-enter; anything else -> setup over
        for sid, v in list(S.items()):
            if v["status"] != "in_trade" or v["ticket"] in open_tickets:
                continue
            deals = [x for x in (mt5.history_deals_get(position=v["ticket"]) or []) if x.entry in (1, 3)]
            if not deals:
                if time.time() - v.get("gone_since", time.time()) > 120:
                    log.warning("ticket %s gone but no close deal found - dropping setup", v["ticket"])
                    del S[sid]; changed = True
                else:
                    v.setdefault("gone_since", time.time())
                continue
            x = deals[-1]
            at_tp = abs(x.price - v["tp"]) <= 0.5
            if v.get("locked") and x.profit > 0 and not at_tp and v["count"] < self.max_re:
                v["status"] = "waiting"
                log.info("Ticket %s closed by the lock (+%.2f). Waiting to %s again at %.2f", v["ticket"], x.profit,
                         "BUY" if v["dir"] == 1 else "SELL", v["entry"])
            else:
                log.info("Ticket %s closed (%.2f) - setup finished", v["ticket"], x.profit)
                del S[sid]
            changed = True
        # 3. waiting setups: end them, or re-enter when the price is back at the original entry
        for sid, v in list(S.items()):
            if v["status"] != "waiting":
                continue
            d = v["dir"]
            px = tick.ask if d == 1 else tick.bid          # the price a new order would get
            over = None
            if ((tick.bid if d == 1 else tick.ask) - v["tp"]) * d >= 0:
                over = "price reached the original target"
            elif (tick.bid if d == 1 else tick.ask) * d <= v["sl"] * d:
                over = "price reached the original stop"
            elif time.time() - v["created"] > self.hours * 3600:
                over = f"{self.hours:.0f} h passed"
            elif guards.friday_flatten_due(now, self.sess, lead_minutes=60):
                over = "weekend protection"
            if over:
                log.info("Re-entry for setup %s cancelled: %s", sid, over)
                del S[sid]; changed = True
                continue
            if (px - v["entry"]) * d > 0:
                continue                                     # not back at the entry yet
            why = gate()
            if why:
                if v.get("blocked") != why:
                    log.info("Re-entry for setup %s held: %s", sid, why)
                    v["blocked"] = why; changed = True
                continue
            tag = f"b{self.magic % 100}-re{v['count'] + 1}-{int(sid) % 10**6}"
            res = mc.open_market(self.sym, d, v["lots"], v["sl"], v["tp"], self.magic,
                                 self.r.get("deviation_points", 200), comment=tag)
            if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
                log.error("Re-entry order failed: %s", getattr(res, "comment", mt5.last_error()))
                continue
            pos = [p for p in (mt5.positions_get(symbol=self.sym) or []) if p.comment == tag]
            v.update(status="in_trade", ticket=pos[0].ticket if pos else res.order, locked=False, count=v["count"] + 1)
            v.pop("blocked", None); v.pop("gone_since", None)
            log.info("RE-ENTERED %s %.2f lots @ %.2f (entry level %.2f) SL %.2f TP %.2f - re-entry %d/%d, ticket %s",
                     "BUY" if d == 1 else "SELL", v["lots"], res.price, v["entry"], v["sl"], v["tp"], v["count"],
                     self.max_re, res.order)
            changed = True
        if changed:
            self._save()

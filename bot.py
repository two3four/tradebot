"""Live XAUUSD scalping bot for MetaTrader 5.

    python bot.py              # trade on the account the terminal is logged into
    python bot.py --dry-run    # log signals only, never send orders
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta

import MetaTrader5 as mt5
import pandas as pd

import guards
import micro_scalp
import mt5_client as mc
import orderflow
import tick_burst
from paper import PaperBook
from settings import TF_SECONDS, in_session, load_config
from strategy import compute_signals

log = logging.getLogger("bot")


class Bot:
    def __init__(self, cfg: dict, dry_run: bool, status_file: str | None = None):
        self.cfg = cfg
        self.dry = dry_run
        self.status_file = status_file
        self.last_event = "started"
        self.last_status_write = 0.0
        s = cfg["symbol"]
        self.sym, self.magic = s["name"], s["magic"]
        self.etf, self.ttf = s["entry_timeframe"], s["trend_timeframe"]
        self.etf_sec, self.ttf_sec = TF_SECONDS[self.etf], TF_SECONDS[self.ttf]
        self.sec = int(s.get("entry_seconds", 0) or 0)   # >0: seconds bars built from live ticks
        if self.sec:
            self.etf_sec, self.etf = self.sec, f"{self.sec}s"
        self.r, self.p, self.sess = cfg["risk"], cfg["strategy"], cfg["session"]
        self.last_bar = None
        self.halted_day = None
        self.last_atr = None
        self.paper = None
        self.fills = None
        self.lockre = None
        if float(cfg["risk"].get("lock_move", 0) or 0) > 0 and not dry_run:   # profit lock + re-entry (reentry.py)
            from reentry import LockReentry
            sf = (status_file or f"status_{self.sym}.json").replace(".json", "_reentry.json")
            self.lockre = LockReentry(self.sym, self.magic, cfg["risk"], cfg["session"], sf, float(cfg["strategy"]["rr"]))
            log.info("Profit lock +%.2f with re-entry at the same price is ON (state in %s)", self.lockre.lock, sf)
        if dry_run:   # dry run = paper trading on live prices with a virtual balance
            # separate paper books per account kind, so cent (USC) and USD numbers never mix
            suffix = "_paper.json" if mc.is_cent(mt5.account_info()) else "_paper_usd.json"
            paper_file = (status_file or f"status_{self.sym}.json").replace(".json", suffix)
            start = cfg.get("paper", {}).get("start_balance", 20000)
            self.paper = PaperBook(paper_file, self.sym, start)
            log.info("PAPER TRADING: virtual balance %.2f (start %.2f), state in %s",
                     self.paper.balance, self.paper.s["start_balance"], paper_file)

    # ------------------------------------------------------------------ account view (real or paper)
    @staticmethod
    def _epoch(dt: datetime) -> float:
        return (dt - datetime(1970, 1, 1)).total_seconds()

    def _book(self, midnight: datetime):
        """(balance, equity, open position count, floating P/L, today closed P/L, entries, last entry)."""
        if self.paper:
            pnl, entries, last = self.paper.today(self._epoch(midnight))
            fl = self.paper.floating()
            last_dt = datetime(1970, 1, 1) + timedelta(seconds=last) if last else None
            return self.paper.balance, self.paper.balance + fl, len(self.paper.positions), fl, pnl, entries, last_dt
        acc = mt5.account_info()
        positions = mc.my_positions(self.sym, self.magic)
        pnl, entries, last = mc.today_stats(self.magic, midnight)
        return (acc.balance, acc.equity, len(positions), sum(p.profit + p.swap for p in positions),
                pnl, entries, last)

    def quick_profit(self) -> float:
        """close_at_profit amount, or 0. Backtests: it wiped the account on every BTC bot, so it only
        applies on DEMO accounts unless close_at_profit_on_real = true is set in [risk]."""
        q = self.r.get("close_at_profit", 0) or 0
        if q > 0 and not mc.is_demo() and not self.r.get("close_at_profit_on_real", False):
            return 0
        return q

    # ------------------------------------------------------------------ checks
    def risk_gate(self, now: datetime) -> str | None:
        """Return a reason string if a new entry is NOT allowed, else None."""
        acc = mt5.account_info()
        if not mc.account_allowed(self.cfg["mt5"], acc) or not mt5.symbol_info(self.sym):
            log.warning("MT5 is now on account %s - not allowed for this bot (or symbol %s missing). "
                        "Restart the bot after switching accounts.", acc.login, self.sym)
            return "wrong account - restart the bot after switching accounts"
        if not self.dry and self.cfg["mt5"].get("demo_only") and not mc.is_demo(acc):
            log.warning("This bot is demo-only and MT5 is on a REAL account %s - not trading.", acc.login)
            return "demo-only bot on a real account"
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        balance, equity, n_open, floating, closed_pnl, entries, last_entry = self._book(midnight)
        floor = self.r.get("stop_if_equity_below", 0)
        if floor and equity < floor:
            log.warning("Equity %.2f is below the floor %.2f - no new trades until you review and change the config.",
                        equity, floor)
            return "equity floor"
        if not in_session(now, self.sess):
            return "outside session"
        if self.halted_day == midnight.date():
            return "daily loss limit hit - halted until tomorrow"
        if n_open >= self.r["max_open_positions"]:
            return "max open positions"
        if self.lockre and n_open + self.lockre.n_waiting() >= self.r["max_open_positions"]:
            return "waiting to re-enter a setup at its entry price (a waiting setup uses a trade slot)"
        start_balance = balance - closed_pnl
        if closed_pnl + floating <= -start_balance * self.r["max_daily_loss_pct"] / 100:
            self.halted_day = midnight.date()
            log.warning("Daily loss limit reached (%.2f). No more trades today.", closed_pnl + floating)
            return "daily loss limit"
        target = self.r.get("daily_profit_target", 0)
        if target and closed_pnl >= target:
            return "daily profit target reached - done for today"
        if entries >= self.r["max_trades_per_day"]:
            return "max trades per day"
        if last_entry and (now - last_entry).total_seconds() < self.r["cooldown_bars"] * self.etf_sec:
            return "cooldown"
        info = mt5.symbol_info(self.sym)
        if info.spread > self.r["max_spread_points"]:
            return f"spread {info.spread} > {self.r['max_spread_points']}"
        if self.fills is None:
            self.fills = guards.FillMonitor(self.r, info.point)
        return (guards.rollover_window(now, self.sess) or guards.pre_weekend(now, self.sess)
                or guards.stale_feed(self.sym, self.r) or guards.news_spike(self.sym, self.last_atr, self.r)
                or self.fills.blocked(midnight.date())
                or (None if self.paper else guards.losses_today(self.magic, self._epoch(midnight), self.r))
                or (None if self.paper else guards.account_kill_switch(self.r, self._epoch(midnight))))

    # ------------------------------------------------------------------ entries
    def second_bars(self, count: int = 400) -> pd.DataFrame:
        """Closed `self.sec`-second bid bars built from live ticks (MT5 has no seconds timeframe)."""
        now = mt5.symbol_info_tick(self.sym).time
        ticks = mt5.copy_ticks_from(self.sym, now - self.sec * (count + 5), 500000, mt5.COPY_TICKS_INFO)
        if ticks is None or len(ticks) < 10:
            raise RuntimeError(f"not enough ticks for seconds bars: {mt5.last_error()}")
        df = pd.DataFrame(ticks)
        s = pd.Series(df["bid"].to_numpy(), index=pd.to_datetime(df["time_msc"], unit="ms"))
        bars = s.resample(f"{self.sec}s", label="left", closed="left").ohlc()
        bars["close"] = bars["close"].ffill()                      # quiet seconds: carry the last price
        for k in ("open", "high", "low"):
            bars[k] = bars[k].fillna(bars["close"])
        bars = bars.iloc[:-1].dropna().reset_index().rename(columns={"index": "time", "time_msc": "time"})
        return bars

    def evaluate_micro(self) -> None:
        """Bot #10: gold micro-pullback checked every second from the last hour of live ticks."""
        now_s = mt5.symbol_info_tick(self.sym).time
        ticks = mt5.copy_ticks_from(self.sym, now_s - 3600, 500000, mt5.COPY_TICKS_ALL)
        if ticks is None or len(ticks) < 100:
            self.last_event = "waiting for ticks"
            return
        sec = micro_scalp.per_second(pd.DataFrame(ticks))
        m1 = mc.rates(self.sym, "M1", 300, start_pos=1)                      # closed 1-minute bars
        atr, reg = micro_scalp.atr_minutes(m1)
        self.last_atr = atr
        direction, why = micro_scalp.signal(sec, atr, reg, self.p)
        stamp = pd.Timestamp(int(sec.index[-1]), unit="s")
        if direction == 0:
            self.last_event = f"checked {stamp:%H:%M:%S}: no setup - {why}"
            return
        side = "BUY" if direction == 1 else "SELL"
        reason = self.risk_gate(mc.server_now(self.sym))
        if reason:
            last = getattr(self, "_skip_log", ("", 0.0))                      # checked every second: log a reason
            if reason != "max open positions" and (reason != last[0] or time.time() - last[1] > 300):   # at most every 5 min
                log.info("%s signal at %s ignored: %s", side, stamp, reason)
                self._skip_log = (reason, time.time())
            self.last_event = f"{side} signal skipped: {reason}"
            return
        log.info("%s setup: %s", side, why)
        self.enter(direction, atr, stamp)

    def evaluate_burst(self) -> None:
        """Bot #12: activity-pump scalper checked every second from the last 11 minutes of live ticks."""
        now_s = mt5.symbol_info_tick(self.sym).time
        ticks = mt5.copy_ticks_from(self.sym, now_s - 660, 500000, mt5.COPY_TICKS_ALL)
        if ticks is None or len(ticks) < 100:
            self.last_event = "waiting for ticks"
            return
        sec = tick_burst.per_second(pd.DataFrame(ticks))
        direction, why = tick_burst.signal(sec, now_s, self.p)
        stamp = pd.Timestamp(int(now_s) - 1, unit="s")
        if direction == 0:
            self.last_event = f"checked {stamp:%H:%M:%S}: no setup - {why}"
            return
        side = "BUY" if direction == 1 else "SELL"
        reason = self.risk_gate(mc.server_now(self.sym))
        if reason:
            last = getattr(self, "_skip_log", ("", 0.0))
            if reason != "max open positions" and (reason != last[0] or time.time() - last[1] > 300):
                log.info("%s signal at %s ignored: %s", side, stamp, reason)
                self._skip_log = (reason, time.time())
            self.last_event = f"{side} signal skipped: {reason}"
            return
        log.info("%s setup: %s", side, why)
        tick = mt5.symbol_info_tick(self.sym)
        px = tick.ask if direction == 1 else tick.bid
        sl_d, tp_d = float(self.p.get("burst_sl", 3.0)), float(self.p.get("burst_tp", 6.0))
        self.last_atr = sl_d
        self.enter(direction, sl_d, stamp, (px - direction * sl_d, px + direction * tp_d))

    def reentry_gate(self, now: datetime) -> str | None:
        """Safety checks for a lock re-entry (no session/cooldown check: the setup was already taken)."""
        acc = mt5.account_info()
        if not mc.account_allowed(self.cfg["mt5"], acc):
            return "wrong account"
        if len(mc.my_positions(self.sym, self.magic)) >= self.r["max_open_positions"]:
            return "max open positions"
        if mt5.symbol_info(self.sym).spread > self.r["max_spread_points"]:
            return "spread too wide"
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        if self.halted_day == midnight.date():
            return "daily loss limit hit"
        return (guards.stale_feed(self.sym, self.r)
                or guards.losses_today(self.magic, self._epoch(midnight), self.r)
                or guards.account_kill_switch(self.r, self._epoch(midnight)))

    def evaluate(self) -> None:
        if self.p.get("type") == "micro_pullback_ticks":
            return self.evaluate_micro()
        if self.p.get("type") == "tick_burst":
            return self.evaluate_burst()
        if self.sec:
            entry = self.second_bars()
        else:
            entry = mc.rates(self.sym, self.etf, 600, start_pos=1)     # closed bars only
        trend = mc.rates(self.sym, self.ttf, 600, start_pos=0)     # forming bar is filtered out
        sig = compute_signals(entry, trend, self.p, self.etf_sec, self.ttf_sec)
        last = sig.iloc[-1]
        self.last_atr = float(last["atr"])
        kind = self.p.get("type", "trend_pullback")
        if last["signal"] == 0 and kind == "range_reversion":
            why = (f"{self.ttf} trend is moving - range bounce only trades sideways markets"
                   if last["trend"] != 0 and self.p.get("only_when_sideways", True)
                   else "sideways - waiting for price to bounce off the edge of the range")
            self.last_event = f"checked {last['time']:%H:%M}: no setup - {why}"
            return
        if last["signal"] == 0 and kind == "breakout":
            self.last_event = (f"checked {last['time']:%H:%M}: no setup - waiting for a strong break of the "
                               f"last {self.p.get('breakout_bars', 20)} bars' high/low")
            return
        if last["signal"] == 0 and kind == "fade_candle":
            self.last_event = (f"checked {last['time']:%H:%M}: no setup - waiting for a candle body of "
                               f"{self.p.get('big_candle_atr', 2.0)}x ATR or more to fade")
            return
        if last["signal"] == 0 and kind == "inside_bar":
            self.last_event = f"checked {last['time']:%H:%M}: no setup - waiting for an inside bar to break"
            return
        if last["signal"] == 0 and kind == "fib_pullback":
            self.last_event = (f"checked {last['time']:%H:%M}: no setup - waiting for a pullback into the 50-61.8% "
                               f"zone of a swing >= {self.p.get('fib_leg_atr', 5)}x ATR")
            return
        if last["signal"] == 0:   # explain on the dashboard why there's no trade
            if last["trend"] == 0:
                why = f"{self.ttf} trend sideways"
            elif not self.p["min_atr"] <= last["atr"] <= self.p["max_atr"]:
                why = f"market too {'quiet' if last['atr'] < self.p['min_atr'] else 'wild'} (ATR {last['atr']:.2f})"
            else:
                why = f"{self.ttf} trend {'UP' if last['trend'] > 0 else 'DOWN'} - waiting for a pullback entry"
            self.last_event = f"checked {last['time']:%H:%M}: no setup - {why}"
            return
        direction = int(last["signal"])
        side = "BUY" if direction == 1 else "SELL"
        now = mc.server_now(self.sym)
        reason = self.risk_gate(now)
        if not reason and self.p.get("flow_filter", False):
            reason = orderflow.blocked(direction, self.p.get("flow_vol_mult", 8), self.p.get("flow_imbalance", 0.3),
                                       self.p.get("flow_block_minutes", 5))
        if reason:
            log.info("%s signal on %s bar ignored: %s", side, last["time"], reason)
            self.last_event = f"{side} signal skipped: {reason}"
            return
        levels = None
        if "sl_price" in sig.columns and pd.notna(last.get("sl_price")):
            levels = (float(last["sl_price"]), float(last["tp_price"]))
        self.enter(direction, float(last["atr"]), last["time"], levels)

    def enter(self, direction: int, atr_val: float, bar_time, levels=None) -> None:
        info = mt5.symbol_info(self.sym)
        tick = mt5.symbol_info_tick(self.sym)
        price = tick.ask if direction == 1 else tick.bid
        min_dist = (info.trade_stops_level + info.spread) * info.point
        if levels:    # stop/target at chart levels (bot #11 Fibonacci): they must still be on the right sides
            sl, tp = round(levels[0], info.digits), round(levels[1], info.digits)
            sl_dist = (price - sl) * direction
            if sl_dist < max(min_dist, 0.3 * atr_val) or (tp - price) * direction < max(min_dist, 0.3 * atr_val):
                log.info("%s skipped: price %.2f moved too close to the stop %.2f / target %.2f",
                         "BUY" if direction == 1 else "SELL", price, sl, tp)
                return
        else:
            sl_dist = atr_val * self.p["sl_atr_mult"]
            if sl_dist < min_dist:
                log.info("SL distance %.2f below broker minimum %.2f - skipping", sl_dist, min_dist)
                return
            sl = round(price - direction * sl_dist, info.digits)
            tp = round(price + direction * sl_dist * self.p["rr"], info.digits)
        balance = self.paper.balance if self.paper else mt5.account_info().balance
        risk_money = balance * self.r["risk_per_trade_pct"] / 100
        otype = mt5.ORDER_TYPE_BUY if direction == 1 else mt5.ORDER_TYPE_SELL
        min_lot_ok = mc.is_demo() and self.r.get("min_lot_on_demo", True)   # never on a real account
        fixed = self.r.get("fixed_lots_real_cent", 0)
        if fixed and not self.paper and not mc.is_demo() and mc.is_cent(mt5.account_info()):
            # user's choice: same $ size as demo (1.00 cent lot = 0.01 standard lot), real cent account only
            if mt5.account_info().balance < self.r.get("fixed_lots_need_balance", 0):   # e.g. only $200 deposited
                fixed = self.r.get("fixed_lots_small_account", fixed)
            step = info.volume_step
            lots = round(min(max(round(fixed / step) * step, info.volume_min), info.volume_max), 8)
            risk_money = abs(mt5.order_calc_profit(otype, self.sym, lots, price, sl) or 0)
            log.info("Fixed size %.2f lots on the real cent account (loss at SL %.2f)", lots, risk_money)
        else:
            lots = mc.calc_lots(self.sym, otype, price, sl, risk_money, allow_min_lot=min_lot_ok)
        if lots <= 0:
            return
        quick = self.quick_profit()
        if quick > 0:   # take-profit at the price where this trade nets `quick` (entry is ask/exit bid: spread included)
            per_unit = abs(mt5.order_calc_profit(otype, self.sym, lots, price, price + direction * 1.0) or 0)
            if per_unit > 0:
                fee = self.r.get("commission_per_lot", 0) * lots
                tp_dist = max((quick + fee) / per_unit, (info.trade_stops_level + 1) * info.point)
                tp = round(price + direction * tp_dist, info.digits)
        side = "BUY" if direction == 1 else "SELL"
        log.info("%s signal (%s bar): %.2f lots @ %.2f SL %.2f TP %.2f (ATR %.2f, risk %.2f)",
                 side, bar_time, lots, price, sl, tp, atr_val, risk_money)
        self.last_event = f"{side} {lots:.2f} lots @ {price:.2f}" + (" (paper)" if self.dry else "")
        if self.paper:
            pos = self.paper.open(direction, lots, price, sl, tp, tick.time, sl_dist)
            log.info("PAPER %s #%s opened: %.2f lots @ %.2f SL %.2f TP %.2f (no real order)",
                     side, pos["id"], lots, price, sl, tp)
            return
        if self.dry:
            log.info("[dry-run] order not sent")
            return
        # idempotency: never enter twice for the same signal bar (e.g. after a restart or a slow confirmation)
        tag = f"b{self.magic % 100}-{int(pd.Timestamp(bar_time).timestamp()) % 10**8}"
        if any(getattr(p, "comment", "") == tag for p in mc.my_positions(self.sym, self.magic)):
            log.warning("Order for bar %s already open (%s) - not sending a duplicate", bar_time, tag)
            return
        t_send = time.perf_counter()
        res = mc.open_market(self.sym, direction, lots, sl, tp, self.magic, self.r["deviation_points"], comment=tag)
        latency_ms = (time.perf_counter() - t_send) * 1000
        if res is not None and res.retcode == mt5.TRADE_RETCODE_DONE and self.fills is not None:
            self.fills.record(datetime.utcnow().date(), price, res.price, direction, latency_ms)
        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
            log.error("Order failed: %s %s", getattr(res, "retcode", None), getattr(res, "comment", ""))
        else:
            log.info("Filled: ticket %s @ %.2f", res.order, res.price)
            if quick > 0 and res.price and abs(res.price - price) > info.point:   # slipped: re-aim the $ target
                new_tp = round(res.price + direction * abs(tp - price), info.digits)
                pos = (mt5.positions_get(ticket=res.order) or [None])[0]
                if pos:
                    r2 = mt5.order_send({"action": mt5.TRADE_ACTION_SLTP, "symbol": self.sym,
                                         "position": pos.ticket, "sl": pos.sl, "tp": new_tp})
                    log.info("Fill slipped %.2f -> TP moved to %.2f (%s)", res.price - price, new_tp,
                             getattr(r2, "comment", mt5.last_error()))

    # ------------------------------------------------------------------ management
    def manage_paper(self) -> None:
        """Close / adjust virtual positions on the live tick: SL, TP, time stop, session end, breakeven."""
        if not self.paper.positions:
            return
        tick = mt5.symbol_info_tick(self.sym)
        info = mt5.symbol_info(self.sym)
        if not tick or not info:
            return
        now = mc.server_now(self.sym)
        max_hold = self.r.get("max_hold_minutes", 0) * 60
        be_r, offset = self.r["breakeven_at_r"], self.r["breakeven_offset_points"] * info.point
        for pos in list(self.paper.positions):
            d = pos["dir"]
            cur = tick.bid if d == 1 else tick.ask            # exit side of the spread
            reason = None
            if (cur - pos["sl"]) * d <= 0:
                reason = "SL" if (pos["sl"] - pos["open"]) * d < 0 else "breakeven"
            elif (cur - pos["tp"]) * d >= 0:
                reason = "TP"
            elif max_hold and tick.time - pos["open_time"] >= max_hold:
                reason = "time stop"
            elif self.sess["close_all_at_end"] and not in_session(now, self.sess):
                reason = "session end"
            if reason:
                pnl = self.paper.close(pos, cur, tick.time, reason)
                side = "BUY" if d == 1 else "SELL"
                log.info("PAPER %s #%s closed (%s) @ %.2f: %+.2f -> paper balance %.2f",
                         side, pos["id"], reason, cur, pnl, self.paper.balance)
                self.last_event = f"paper {side} closed ({reason}) {pnl:+.2f}"
                continue
            if be_r > 0 and not self.quick_profit() and not pos["be"] and (cur - pos["open"]) * d >= be_r * pos["R"]:
                pos["sl"], pos["be"] = round(pos["open"] + d * offset, info.digits), True
                self.paper.save()
                log.info("PAPER #%s: stop moved to breakeven %.2f", pos["id"], pos["sl"])

    def manage(self) -> None:
        if self.paper:
            return self.manage_paper()
        positions = mc.my_positions(self.sym, self.magic)
        if self.lockre:
            info, tick, now = mt5.symbol_info(self.sym), mt5.symbol_info_tick(self.sym), mc.server_now(self.sym)
            self.lockre.step(positions, info, tick, now, lambda: self.reentry_gate(now))
            positions = mc.my_positions(self.sym, self.magic)
            w = self.lockre.describe()
            if w:
                self.last_event = w
        if not positions:
            return
        info = mt5.symbol_info(self.sym)
        tick = mt5.symbol_info_tick(self.sym)
        now = mc.server_now(self.sym)

        if guards.friday_flatten_due(now, self.sess):
            for p in positions:
                log.info("Weekend protection: Friday %s flatten - closing ticket %s", self.sess["flatten_friday_at"], p.ticket)
                if not self.dry:
                    res = mc.close_position(p, self.r["deviation_points"])
                    if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
                        log.error("Close failed: %s", getattr(res, "comment", mt5.last_error()))
            return
        if self.sess["close_all_at_end"] and not in_session(now, self.sess):
            for p in positions:
                log.info("Session over - closing ticket %s", p.ticket)
                if not self.dry:
                    mc.close_position(p, self.r["deviation_points"])
            return

        max_hold = self.r.get("max_hold_minutes", 0) * 60
        if max_hold:
            server_epoch = (now - datetime(1970, 1, 1)).total_seconds()
            still_open = []
            for p in positions:
                if server_epoch - p.time >= max_hold:
                    log.info("Ticket %s held %d min - time stop, closing", p.ticket, (server_epoch - p.time) // 60)
                    if not self.dry:
                        res = mc.close_position(p, self.r["deviation_points"])
                        if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
                            log.error("Close failed: %s", getattr(res, "comment", mt5.last_error()))
                            still_open.append(p)
                else:
                    still_open.append(p)
            positions = still_open

        be_r, trail = self.r["breakeven_at_r"], self.r["trail_atr_mult"]
        if self.quick_profit() > 0:
            return   # quick take-profit is tiny: breakeven/trailing would only cut it short
        offset = self.r["breakeven_offset_points"] * info.point
        min_gap = (info.trade_stops_level + 1) * info.point
        for p in positions:
            is_buy = p.type == mt5.POSITION_TYPE_BUY
            d = 1 if is_buy else -1
            if not p.tp:
                continue
            R = abs(p.tp - p.price_open) / self.p["rr"]          # TP never moves, so R is recoverable
            cur = tick.bid if is_buy else tick.ask
            gain = (cur - p.price_open) * d
            new_sl = None
            be_price = p.price_open + d * offset
            at_be = p.sl and (p.sl - be_price) * d >= 0
            if be_r > 0 and not at_be and gain >= be_r * R:
                new_sl = be_price
            if trail > 0 and at_be and self.last_atr:
                cand = cur - d * self.last_atr * trail
                if (cand - p.sl) * d > info.point:
                    new_sl = cand
            if new_sl is None:
                continue
            new_sl = round(new_sl, info.digits)
            if (cur - new_sl) * d < min_gap:
                continue
            log.info("Ticket %s: moving SL %.2f -> %.2f", p.ticket, p.sl, new_sl)
            if not self.dry:
                res = mc.modify_sl(p, new_sl)
                if res is None or res.retcode != mt5.TRADE_RETCODE_DONE:
                    log.error("SL modify failed: %s", getattr(res, "comment", mt5.last_error()))

    # ------------------------------------------------------------------ status for the dashboard
    def write_status(self) -> None:
        if not self.status_file or time.time() - self.last_status_write < 3:
            return
        self.last_status_write = time.time()
        acc = mt5.account_info()
        info = mt5.symbol_info(self.sym)
        now = mc.server_now(self.sym)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        closed_pnl, entries, _ = mc.today_stats(self.magic, midnight)
        positions = mc.my_positions(self.sym, self.magic)
        status = {
            "updated": time.time(), "pid": os.getpid(), "server_time": now.strftime("%Y-%m-%d %H:%M:%S"),
            "symbol": self.sym, "dry_run": self.dry, "currency": acc.currency,
            "balance": acc.balance, "equity": acc.equity,
            "today_closed_pnl": closed_pnl, "today_entries": entries,
            "floating_pnl": sum(p.profit + p.swap for p in positions),
            "daily_profit_target": self.r.get("daily_profit_target", 0),
            "risk_pct": self.r["risk_per_trade_pct"], "spread": info.spread if info else None,
            "in_session": in_session(now, self.sess), "last_atr": self.last_atr,
            "last_event": self.last_event, "halted_today": self.halted_day == midnight.date(),
            "algo_trading": bool(mt5.terminal_info().trade_allowed),
            "positions": [{"ticket": p.ticket, "side": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                           "lots": p.volume, "open": p.price_open, "sl": p.sl, "tp": p.tp,
                           "profit": p.profit} for p in positions],
            # every open trade on the account (other bots, test trades, manual trades)
            "account_positions": [{"ticket": p.ticket, "symbol": p.symbol, "magic": p.magic, "comment": p.comment,
                                   "side": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL", "lots": p.volume,
                                   "open": p.price_open, "sl": p.sl, "tp": p.tp, "profit": p.profit + p.swap}
                                  for p in (mt5.positions_get() or [])],
        }
        if self.paper:
            tick = mt5.symbol_info_tick(self.sym)
            ppnl, pentries, _ = self.paper.today(self._epoch(midnight))
            pfl = self.paper.floating()
            status["paper"] = {
                "start_balance": self.paper.s["start_balance"], "balance": self.paper.balance,
                "equity": self.paper.balance + pfl, "floating_pnl": pfl,
                "today_closed_pnl": ppnl, "today_entries": pentries,
                "total_pnl": self.paper.balance - self.paper.s["start_balance"],
                "trades": len(self.paper.s["closed"]),
                "wins": sum(1 for c in self.paper.s["closed"] if c["pnl"] > 0),
                "positions": [{"ticket": p["id"], "side": "BUY" if p["dir"] == 1 else "SELL", "lots": p["lots"],
                               "open": p["open"], "sl": p["sl"], "tp": p["tp"],
                               "profit": self.paper.profit(p, tick.bid if p["dir"] == 1 else tick.ask) if tick else 0}
                              for p in self.paper.positions],
                "recent": [{"id": c["id"], "side": "BUY" if c["dir"] == 1 else "SELL", "lots": c["lots"],
                            "open": c["open"], "close": c["close"], "reason": c["reason"], "pnl": c["pnl"],
                            "time": (datetime(1970, 1, 1) + timedelta(seconds=c["close_time"])).strftime("%m-%d %H:%M")}
                           for c in self.paper.s["closed"][-15:]][::-1],
            }
        tmp = self.status_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(status, f)
        for _ in range(10):   # Windows refuses the swap while the dashboard is reading the file
            try:
                os.replace(tmp, self.status_file)
                break
            except PermissionError:
                time.sleep(0.05)
        # if it still failed, the next update (3 s later) writes it - never stall trading for this
        self.write_mt5_status(status)

    def write_mt5_status(self, status: dict) -> None:
        """One-line status in MT5's shared Files folder, shown on the chart by the ScalperBots indicator."""
        try:
            folder = os.path.join(mt5.terminal_info().commondata_path, "Files")
            open_n = len(status.get("positions") or [])
            line = (f"{time.strftime('%H:%M:%S')} | open trades {open_n}/{self.r['max_open_positions']} | "
                    f"{self.last_event}")
            with open(os.path.join(folder, f"ScalperBots_{self.magic}.txt"), "w", encoding="ascii",
                      errors="replace") as f:
                f.write(line)
        except Exception:   # cosmetic only
            log.debug("MT5 status file write failed", exc_info=True)

    # ------------------------------------------------------------------ loop
    def run(self, poll: float = 1.0) -> None:
        log.info("Running on %s %s (trend %s)%s. Ctrl+C to stop.",
                 self.sym, self.etf, self.ttf, " [DRY RUN]" if self.dry else "")
        while True:
            try:
                mc.ensure_connected(self.cfg)
                self.manage()
                guards.stale_feed(self.sym, self.r)          # keeps the feed-freshness tracker current
                if self.sec:   # seconds mode: a new bucket every `sec` seconds of server time
                    tk = mt5.symbol_info_tick(self.sym)
                    bar = [{"time": (tk.time // self.sec) * self.sec}] if tk else None
                else:
                    bar = mt5.copy_rates_from_pos(self.sym, mc.TF_MAP[self.etf], 1, 1)
                if bar is not None and len(bar):
                    t = int(bar[0]["time"])
                    if t != self.last_bar:
                        first = self.last_bar is None
                        self.last_bar = t
                        if not first:                 # don't trade a stale signal on startup
                            self.evaluate()
                try:
                    self.write_status()
                except Exception:      # dashboard status is cosmetic; never let it pause trade management
                    log.debug("status write failed", exc_info=True)
            except KeyboardInterrupt:
                raise
            except Exception:
                log.exception("Loop error (continuing)")
                time.sleep(5)
            time.sleep(poll)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.toml")
    ap.add_argument("--dry-run", action="store_true", help="log signals, never send orders")
    ap.add_argument("--log", default="bot.log", help="log file")
    ap.add_argument("--status", default=None, help="JSON status file for the dashboard")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout),
                                  logging.FileHandler(args.log, encoding="utf-8")])
    cfg = load_config(args.config)
    mc.connect(cfg)
    if not args.dry_run and cfg["mt5"].get("demo_only") and not mc.is_demo():
        log.error("This bot is demo-only: log MT5 into a DEMO account to run it live. Exiting.")
        mt5.shutdown()
        sys.exit(1)
    try:
        Bot(cfg, args.dry_run, args.status).run()
    except KeyboardInterrupt:
        log.info("Stopped by user. Open positions keep their SL/TP on the broker side.")
    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
